"""Exact per-frame optimizer (mixed-integer program, HiGHS via scipy).

For one frame (caps known) and one Profile, find the stat line that maximises the
meta score subject to every Build Creator rule:
    25 <= stat_i <= attr_ceiling_i,  links, bar budget (1/pt to 89, 3/pt above).
Badge tiers, badge points and takeovers are modelled with binaries, so badge
thresholds are hit exactly instead of approximately.  The solution is then
filled to a MAXED bar (the game demands it) and re-scored with the exact
simulator, so the reported numbers never depend on the MILP model.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from typing import Sequence

import numpy as np
from scipy.optimize import LinearConstraint, Bounds, milp
from scipy.sparse import coo_matrix

from . import sim
from .meta import CURVE_BANDS, Profile, score

N = sim.N


def _segments():
    """Segments of [25,99] with constant (cost, curve-marginal)."""
    cuts = sorted({25, 99, sim.TIER_BREAK} | {lo for lo, _, _ in CURVE_BANDS} | {hi for _, hi, _ in CURVE_BANDS})
    segs = []
    for lo, hi in zip(cuts, cuts[1:]):
        cost = 1 if hi <= sim.TIER_BREAK else sim.TIER2_W
        m = next(mm for a, b, mm in CURVE_BANDS if a <= lo < b)
        segs.append((lo, hi, cost, m))
    return segs


SEGS = _segments()


@dataclass
class Model:
    """MILP skeleton for one (position, profile); frames only change bounds/rhs."""
    pos: str
    c: np.ndarray
    A: object
    lb_con: np.ndarray
    ub_con: np.ndarray
    integrality: np.ndarray
    lb: np.ndarray
    ub: np.ndarray
    stat_ix: list
    seg_ix: list            # per attr: list of (var, lo, hi)
    x_ix: dict              # (attr, value) -> var
    budget_row: int
    y_ix: dict
    sel_ix: dict


def build_model(pos: str, prof: Profile) -> Model:
    nv = 0
    c, lb, ub, integ = [], [], [], []

    def var(cost=0.0, lo=0.0, hi=1.0, integer=1):
        nonlocal nv
        c.append(cost); lb.append(lo); ub.append(hi); integ.append(integer)
        nv += 1
        return nv - 1

    rows, cols, vals, rlo, rhi = [], [], [], [], []
    nr = 0

    def row(entries, lo, hi):
        nonlocal nr
        for v, a in entries:
            rows.append(nr); cols.append(v); vals.append(a)
        rlo.append(lo); rhi.append(hi)
        nr += 1
        return nr - 1

    stat_ix = [var(0, 25, 99, 1) for _ in range(N)]
    seg_ix = []
    budget_entries = []
    for i, k in enumerate(sim.ATTRS):
        w = prof.attr_w * prof.attr_weight.get(k, 0.0)
        lst = []
        for lo, hi, cost, m in SEGS:
            v = var(-w * m, 0, hi - lo, 0)
            lst.append((v, lo, hi))
            budget_entries.append((v, cost))
        seg_ix.append(lst)
        row([(stat_ix[i], 1.0)] + [(v, -1.0) for v, _, _ in lst], 25, 25)
    budget_row = row(budget_entries, -np.inf, 0)  # rhs set per frame

    for f, t, gap in sim.LINKS:
        row([(stat_ix[t], 1.0), (stat_ix[f], -1.0)], -gap, np.inf)

    # thresholds needed by badges / takeovers / min stats
    x_ix = {}

    def x(i, v):
        if (i, v) not in x_ix:
            xv = var(0, 0, 1, 1)
            x_ix[(i, v)] = xv
            row([(stat_ix[i], 1.0), (xv, -(v - 25))], 25, np.inf)
        return x_ix[(i, v)]

    # badges
    mult = sim.position_rules(pos)["badgeMultiplier"]
    y_ix = {}
    pts_entries = []
    for n in sim.BADGE_NAMES:
        b = sim.BADGES[n]
        if b.get("pointsOnly"):
            continue
        val = prof.badge_w * prof.badge_value.get(n, 0.0)
        tv = getattr(prof, "tier_values", None) or {}
        prev_cost, prev_y, prev_val = 0, None, 0.0
        for t in sim.TIERS:
            reqs = b["tiers"].get(t) or []
            if not reqs:
                continue
            dcost = sim.TIER_COST[t] - prev_cost
            dval = (tv[t] - prev_val) if tv else dcost
            yv = var(-val * dval, 0, 1, 1)
            y_ix[(n, t)] = yv
            pts_entries.append((yv, -mult * dcost))
            rvars = []
            for r in reqs:
                rv = var(0, 0, 1, 1)
                rvars.append(rv)
                for kk, vv in r.items():
                    row([(rv, 1.0), (x(sim.IDX[kk], vv), -1.0)], -np.inf, 0)
            row([(yv, 1.0)] + [(rv, -1.0) for rv in rvars], -np.inf, 0)
            if prev_y is not None:
                row([(yv, 1.0), (prev_y, -1.0)], -np.inf, 0)
            prev_cost, prev_y = sim.TIER_COST[t], yv
            prev_val = tv.get(t, 0.0) if tv else 0.0
    # badge points (integer, floor of mult * total cost)
    if prof.points_w:
        pv = var(-prof.points_w, 0, 1000, 1)
        row([(pv, 1.0)] + pts_entries, -np.inf, 0)

    # takeovers: pick the single best unlocked one
    sel_ix = {}
    sel_entries = []
    for r in sim.TAKEOVERS:
        if not sim.takeover_allowed(r, pos):
            continue
        val = prof.takeover_w * prof.takeover_value.get(r["name"], 0.0)
        if r["always"]:
            sv = var(-val, 0, 1, 1)
        else:
            sv = var(-val, 0, 1, 1)
            qvars = []
            for p in r["paths"]:
                qv = var(0, 0, 1, 1)
                qvars.append(qv)
                for kk, vv in p.items():
                    row([(qv, 1.0), (x(sim.IDX[kk], vv), -1.0)], -np.inf, 0)
            row([(sv, 1.0)] + [(q, -1.0) for q in qvars], -np.inf, 0)
        sel_ix[r["name"]] = sv
        sel_entries.append((sv, 1.0))
    if sel_entries:
        if prof.require_takeover:
            # required takeover must be unlockable; it need not be the "selected" one
            pass
        row(sel_entries, -np.inf, 1)

    A = coo_matrix((vals, (rows, cols)), shape=(nr, nv)).tocsr()
    return Model(pos, np.array(c), A, np.array(rlo, float), np.array(rhi, float), np.array(integ),
                 np.array(lb, float), np.array(ub, float), stat_ix, seg_ix, x_ix, budget_row, y_ix, sel_ix)


_MODEL_CACHE: dict = {}


def get_model(pos: str, prof: Profile) -> Model:
    import json
    key = (pos, json.dumps(prof.to_dict(), sort_keys=True))
    m = _MODEL_CACHE.get(key)
    if m is None:
        if len(_MODEL_CACHE) > 64:
            _MODEL_CACHE.clear()
        m = _MODEL_CACHE[key] = build_model(pos, prof)
    return m


@dataclass
class Result:
    frame: sim.Frame
    stats: list
    caps: list
    score: float
    detail: dict
    badge_points: int
    badges: dict
    takeovers: list
    feasible: bool
    status: str

    def to_dict(self) -> dict:
        return {"frame": self.frame.to_dict(), "label": self.frame.label(),
                "stats": dict(zip(sim.ATTRS, self.stats)), "caps": dict(zip(sim.ATTRS, self.caps)),
                "score": self.score, "detail": self.detail, "badge_points": self.badge_points,
                "badges": self.badges, "takeovers": self.takeovers, "feasible": self.feasible,
                "status": self.status}


def solve_frame(frame: sim.Frame, caps: Sequence[int], prof: Profile, time_limit: float = 10.0) -> Result:
    m = get_model(frame.pos, prof)
    lb, ub = m.lb.copy(), m.ub.copy()
    rhi = m.ub_con.copy()
    ceil = [sim.attr_ceiling(caps, i) for i in range(N)]
    for i in range(N):
        ub[m.stat_ix[i]] = ceil[i]
        floor_i = prof.min_stats.get(sim.ATTRS[i], 25)
        if floor_i > ceil[i]:
            return Result(frame, [], list(caps), -math.inf, {}, 0, {}, [], False, "min_stats above cap")
        lb[m.stat_ix[i]] = floor_i
        for v, lo, hi in m.seg_ix[i]:
            ub[v] = max(0, min(hi, ceil[i]) - lo)
    for (i, v), xv in m.x_ix.items():
        if v > ceil[i]:
            ub[xv] = 0
    for n, t in (prof.min_badges or {}).items():
        yv = m.y_ix.get((n, t))
        if yv is None:
            return Result(frame, [], list(caps), -math.inf, {}, 0, {}, [], False, f"unknown badge tier {n}/{t}")
        lb[yv] = 1
    if prof.require_takeover:
        sv = m.sel_ix.get(prof.require_takeover)
        if sv is None:
            return Result(frame, [], list(caps), -math.inf, {}, 0, {}, [], False, "takeover not allowed at position")
        lb[sv] = 1
    B = sim.budget(caps, frame.pos)
    rhi[m.budget_row] = B
    res = milp(m.c, constraints=LinearConstraint(m.A, m.lb_con, rhi), integrality=m.integrality,
               bounds=Bounds(lb, ub), options={"time_limit": time_limit, "disp": False, "mip_rel_gap": 1e-4})
    if res.x is None:
        return Result(frame, [], list(caps), -math.inf, {}, 0, {}, [], False, res.message)
    stats = [int(round(res.x[v])) for v in m.stat_ix]
    pri = sorted(sim.ATTRS, key=lambda k: -prof.attr_weight.get(k, 0.0))
    stats = sim.fill_bar(stats, caps, frame.pos, priority=pri)
    s = score(stats, frame.pos, prof)
    rep = sim.badges(stats, frame.pos)
    errs = sim.validate_build(stats, caps, frame.pos)
    return Result(frame, stats, list(caps), s.total, s.to_dict(), rep.badge_points, rep.unlocked,
                  sim.takeovers(stats, frame.pos), not errs and s.meets_requirements,
                  "ok" if not errs else "; ".join(errs))


def lp_bound(frame: sim.Frame, caps: Sequence[int], prof: Profile) -> float:
    """LP-relaxation upper bound of the profile objective for a frame (fast screen, ~15 ms)."""
    m = get_model(frame.pos, prof)
    lb, ub = m.lb.copy(), m.ub.copy()
    rhi = m.ub_con.copy()
    for i in range(N):
        ce = sim.attr_ceiling(caps, i)
        fl = prof.min_stats.get(sim.ATTRS[i], 25)
        if fl > ce:
            return -math.inf
        ub[m.stat_ix[i]] = ce
        lb[m.stat_ix[i]] = fl
        for v, lo, hi in m.seg_ix[i]:
            ub[v] = max(0, min(hi, ce) - lo)
    for (i, v), xv in m.x_ix.items():
        if v > sim.attr_ceiling(caps, i):
            ub[xv] = 0
    for n, t in (prof.min_badges or {}).items():
        yv = m.y_ix.get((n, t))
        if yv is None:
            return -math.inf
        lb[yv] = 1
    if prof.require_takeover:
        sv = m.sel_ix.get(prof.require_takeover)
        if sv is None:
            return -math.inf
        lb[sv] = 1
    rhi[m.budget_row] = sim.budget(caps, frame.pos)
    res = milp(m.c, constraints=LinearConstraint(m.A, m.lb_con, rhi), integrality=np.zeros_like(m.integrality),
               bounds=Bounds(lb, ub), options={"disp": False})
    return -res.fun if res.x is not None else -math.inf
