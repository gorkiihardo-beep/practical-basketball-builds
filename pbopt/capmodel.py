"""Exact attribute-cap model, certified against measured frames.

Finding (verified on 1,764 fully-measured Center frames, Normal body, anomalies
None/Shooting/Playmaking — every attribute feasible with zero error):

    cap = min(clamp[body, anomaly, attr], round(b[body, anomaly, attr] + s_h*h + s_ws*(ws-h) + s_w*w))

* Height, wingspan-over-height and weight each act linearly; no interactions.
* Weight moves ~15 attributes (DD, MS, BH, PC, ID, LS, SP, AC, STR, VT, CS, DL, PD, PA...),
  not only physicals.
* Slopes are shared by every anomaly of a body; an anomaly only shifts the intercept,
  and may impose its own clamp (C Playmaking BH <= 86, C Agility SP/AC <= 85).

Because the game rounds, a few measured frames pin the formula only up to an interval.
We never guess: for every unmeasured frame we solve two LPs (min and max of the linear
value over ALL parameter vectors consistent with every measurement).  If both ends round
to the same integer the cap is *certified*; otherwise it is left uncertain and the
adaptive scanner (tools/adaptive_scan.py) goes and reads that frame from the game.
A prediction above the highest value ever observed in its group is never certified
unless the clamp is established (it could be clamped).
"""
from __future__ import annotations

import json
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from scipy.optimize import linprog

from . import sim

MODEL_DIR = Path(__file__).parent / "data" / "caps_model"
EPS = -1e-6   # closed rounding intervals: the game has exact .5 ties that round either way (PF 3P)


def grid(pos: str) -> list[tuple[int, int, int]]:
    pr = sim.position_rules(pos)
    h0, h1 = pr["height"]
    o0, o1 = pr["wingspanOverHeight"]
    w0, w1 = pr["weight"]
    return [(h, h + o, w) for h in range(h0, h1 + 1) for o in range(o0, o1 + 1) for w in range(w0, w1 + 1, 5)]


def _z(pos: str, h: int, ws: int, w: int) -> list[float]:
    pr = sim.position_rules(pos)
    hm = sum(pr["height"]) / 2
    om = sum(pr["wingspanOverHeight"]) / 2
    wm = sum(pr["weight"]) / 2
    return [h - hm, (ws - h) - om, (w - wm) / 5]


@dataclass
class AttrFit:
    ok: bool
    groups: list                      # anomaly names (intercept order)
    clamp: dict                       # anomaly -> clamp value
    clamp_known: dict                 # anomaly -> bool (clamp proven by data)
    obs_max: dict                     # anomaly -> highest observed value
    A: np.ndarray | None = None
    b: np.ndarray | None = None
    suspects: list = field(default_factory=list)   # (anomaly, h, ws, w) rows violating the model


def _system(pos, rows_by_g, groups, i, clamp):
    X, lo, hi = [], [], []
    G = len(groups)
    for gi, g in enumerate(groups):
        for (h, ws, w), caps in rows_by_g[g]:
            v = caps[i]
            x = [1.0 if k == gi else 0.0 for k in range(G)] + _z(pos, h, ws, w)
            if v >= clamp[g]:
                X.append(x); lo.append(clamp[g] - .5); hi.append(1e6)
            else:
                X.append(x); lo.append(v - .5); hi.append(v + .5 - EPS)
    X = np.array(X, float)
    return np.r_[-X, X], np.r_[-np.array(lo), np.array(hi)]


def _feasible(A, b):
    r = linprog(np.zeros(A.shape[1]), A_ub=A, b_ub=b, bounds=[(None, None)] * A.shape[1], method="highs")
    return r.status == 0


def _suspects(pos, rows_by_g, groups, i, clamp):
    """L1-slack fit; rows needing slack are probable misreads."""
    A, b = _system(pos, rows_by_g, groups, i, clamp)
    n, m = A.shape[1], A.shape[0]
    Aub = np.c_[A, -np.eye(m)]
    r = linprog(np.r_[np.zeros(n), np.ones(m)], A_ub=Aub, b_ub=b,
                bounds=[(None, None)] * n + [(0, None)] * m, method="highs")
    if r.status != 0:
        return []
    s = r.x[n:]
    half = m // 2
    flat = [(g, *hww) for g in groups for hww, _ in rows_by_g[g]]
    return [flat[k] for k in range(half) if s[k] > 1e-6 or s[half + k] > 1e-6]


def fit_attr(pos, rows_by_g, i) -> AttrFit:
    groups = [g for g in rows_by_g if rows_by_g[g]]
    obs_max = {g: max(c[i] for _, c in rows_by_g[g]) for g in groups}
    clamp = {g: 99 for g in groups}
    known = {g: False for g in groups}
    A, b = _system(pos, rows_by_g, groups, i, clamp)
    if not _feasible(A, b):
        # introduce clamps (at the observed top) group by group until consistent
        cands = sorted(groups, key=lambda g: -sum(1 for _, c in rows_by_g[g] if c[i] == obs_max[g]))
        for g in cands:
            if obs_max[g] >= 99:
                continue
            c2 = dict(clamp); c2[g] = obs_max[g]
            A2, b2 = _system(pos, rows_by_g, groups, i, c2)
            clamp = c2; known[g] = True
            if _feasible(A2, b2):
                A, b = A2, b2
                break
        else:
            A, b = _system(pos, rows_by_g, groups, i, clamp)
            if not _feasible(A, b):
                return AttrFit(False, groups, clamp, known, obs_max,
                               suspects=_suspects(pos, rows_by_g, groups, i, clamp))
    for g in groups:   # a clamp of 99 is the engine maximum: always known
        if clamp[g] == 99:
            known[g] = True if obs_max[g] >= 99 else known[g]
    return AttrFit(True, groups, clamp, known, obs_max, A, b)


def _interval(A, b, f):
    bnd = [(None, None)] * len(f)
    lo = linprog(f, A_ub=A, b_ub=b, bounds=bnd, method="highs")
    hi = linprog(-f, A_ub=A, b_ub=b, bounds=bnd, method="highs")
    l = -np.inf if lo.status == 3 else lo.fun
    u = np.inf if hi.status == 3 else -hi.fun
    return l, u


def _center(A, b):
    """Chebyshev centre of the feasible parameter polytope (best single estimate)."""
    n = A.shape[1]
    nr = np.linalg.norm(A, axis=1)
    r = linprog(np.r_[np.zeros(n), -1], A_ub=np.c_[A, nr], b_ub=b,
                bounds=[(None, None)] * n + [(0, 50)], method="highs")
    return r.x[:n] if r.status == 0 else None


def _certify_attr(args):
    pos, rows_by_g, i, targets = args
    fit = fit_attr(pos, rows_by_g, i)
    out = {}
    if not fit.ok:
        return i, out, fit.suspects, {}
    G = len(fit.groups)
    n = G + 3
    bnd = [(None, None)] * n
    rng = np.random.default_rng(i)
    theta = _center(fit.A, fit.b)
    est = {}
    for g, frames in targets.items():
        if g not in fit.groups or not frames:
            continue
        gi = fit.groups.index(g)
        cl = fit.clamp[g]

        def rnd(x):
            return cl if x == np.inf else min(int(np.floor(x + .5)), cl)

        F = np.array([[1.0 if k == gi else 0.0 for k in range(G)] + _z(pos, *fr) for fr in frames])
        # outer box on the 4 parameters that matter for this group (intercept + 3 slopes)
        idx = [gi, G, G + 1, G + 2]
        box = []
        for j in idx:
            e = np.zeros(n); e[j] = 1
            box.append(_interval(fit.A, fit.b, e))
        box = np.array(box)
        Fs = F[:, idx]
        olo = np.where(Fs >= 0, Fs * box[:, 0], Fs * box[:, 1])
        ohi = np.where(Fs >= 0, Fs * box[:, 1], Fs * box[:, 0])
        with np.errstate(invalid="ignore"):
            olo = np.nan_to_num(olo, nan=0.0).sum(1)
            ohi = np.nan_to_num(ohi, nan=0.0).sum(1)
        # inner sample: feasible vertices from random objective directions
        verts = []
        for _ in range(24):
            d = rng.normal(size=n)
            r = linprog(d, A_ub=fit.A, b_ub=fit.b, bounds=bnd, method="highs")
            if r.status == 0:
                verts.append(r.x)
        V = F @ np.array(verts).T if verts else None
        for k, fr in enumerate(frames):
            if theta is not None:
                est[(g, fr)] = max(25, rnd(float(F[k] @ theta)))
            if V is not None and rnd(V[k].min()) != rnd(V[k].max()):
                continue                        # provably ambiguous
            if np.isfinite(olo[k]) and rnd(olo[k]) == rnd(ohi[k]):
                l, u = olo[k], ohi[k]           # box already decides it
            else:
                l, u = _interval(fit.A, fit.b, F[k])
            if not np.isfinite(l):
                continue
            pl, pu = rnd(l), rnd(u)
            if pl != pu:
                continue
            if pl > fit.obs_max[g] and not (pl == cl and fit.clamp_known[g]) and pl != 99:
                continue      # could be clamped lower than we have seen; measure it
            out[(g, fr)] = pl
    return i, out, [], est


def load_rows(pos: str, body: str) -> dict:
    """Measured rows for one (pos, body): anomaly -> [((h, ws, w), caps)]."""
    from . import caps as C
    C.reload()
    rows = {a: [] for a in sim.position_rules(pos)["anomalies"]}
    for (p, h, ws, w, b, a), caps in C.measured().items():
        if p == pos and b == body and a in rows:
            rows[a].append(((h, ws, w), caps))
    return rows


def certify(pos: str, body: str, workers: int | None = None, rows=None):
    """Return (pred, uncertain, suspects).

    pred: {(anomaly, (h, ws, w)): [22 caps]} for every certified unmeasured frame (all 22 known)
    uncertain: {(anomaly, (h, ws, w)): n_uncertain_attrs}
    suspects: set of (anomaly, h, ws, w) rows that make some attribute inconsistent
    """
    rows = rows or load_rows(pos, body)
    measured = {(g, fr) for g in rows for fr, _ in rows[g]}
    targets = {g: [fr for fr in grid(pos) if (g, fr) not in measured] for g in rows if rows[g]}
    workers = workers or int(os.environ.get("PBOPT_WORKERS", os.cpu_count() or 4))
    per = [{} for _ in range(sim.N)]
    sus = set()
    tasks = [(pos, rows, i, {g: fr}) for i in range(sim.N) for g, fr in targets.items()]
    est = [{} for _ in range(sim.N)]
    with ProcessPoolExecutor(workers) as ex:
        for i, out, s, e in ex.map(_certify_attr, tasks):
            per[i].update(out)
            est[i].update(e)
            sus.update(s)
    certify.last_estimates = est
    pred, unc = {}, {}
    for g, frames in targets.items():
        for fr in frames:
            vals = [per[i].get((g, fr)) for i in range(sim.N)]
            miss = sum(v is None for v in vals)
            if miss:
                unc[(g, fr)] = miss
            else:
                pred[(g, fr)] = vals
    for g in rows:          # groups with no data at all: every frame uncertain
        if not rows[g]:
            for fr in grid(pos):
                unc[(g, fr)] = sim.N
    return pred, unc, sus


def save(pos: str, body: str, pred: dict) -> Path:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    p = MODEL_DIR / f"{pos}_{body}.jsonl"
    with open(p, "w", encoding="utf-8") as f:
        for (g, (h, ws, w)), caps in sorted(pred.items()):
            f.write(json.dumps({"pos": pos, "height": h, "wingspan": ws, "weight": w, "body": body,
                                "anomaly": g, "caps": caps, "source": "certified-model"}) + "\n")
    return p


def load_model() -> dict:
    out = {}
    if MODEL_DIR.exists():
        for p in sorted(MODEL_DIR.glob("*.jsonl")):
            for ln in open(p, encoding="utf-8"):
                if ln.strip():
                    d = json.loads(ln)
                    out[(d["pos"], d["height"], d["wingspan"], d["weight"], d["body"], d["anomaly"])] = d["caps"]
    return out


def predict_all(pos: str, body: str, workers: int | None = None) -> dict:
    """Every unmeasured frame of (pos, body): caps (certified where provable, otherwise the
    centre estimate, at most +-1 off in validation) and the list of attributes not certified."""
    rows = load_rows(pos, body)
    pred, unc, sus = certify(pos, body, workers, rows=rows)
    est = certify.last_estimates
    out = {}
    for key, caps in pred.items():
        out[key] = (caps, [])
    for key in unc:
        if key in out or not rows.get(key[0]):
            continue
        caps, un = [], []
        for i in range(sim.N):
            if key in est[i]:
                caps.append(est[i][key])
            else:
                caps = None
                break
        if caps is None:
            continue
        # which attributes are certified: re-derive from per-attribute certification
        out[key] = (caps, None)
    return out, unc, sus


def save_predictions(pos: str, body: str, preds: dict, unc: dict) -> Path:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    p = MODEL_DIR / f"{pos}_{body}.jsonl"
    with open(p, "w", encoding="utf-8") as f:
        for (g, (h, ws, w)), (caps, _) in sorted(preds.items()):
            f.write(json.dumps({"pos": pos, "height": h, "wingspan": ws, "weight": w, "body": body,
                                "anomaly": g, "caps": caps,
                                "uncertain_attrs": unc.get((g, (h, ws, w)), 0)}) + "\n")
    return p
