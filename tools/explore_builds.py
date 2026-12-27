"""Explore many builds: for a big sample of frames, make six kinds of maxed build each.

Kinds (every one is a legal, BUILD MAXED OUT build under the game's rules):
  points  - most badge points (exact MILP, every badge valued by its tier cost)
  count   - most badges unlocked (exact MILP, any tier counts ~1, higher tiers tie-break)
  meta    - the position's meta profile (exact MILP, same scoring as the Build Finder)
  total   - highest total stats (cheap points first: every point up to 89 costs 1, above 89 costs 3)
  low     - lowest total stats while still maxed (bar spent on the expensive 90+ points first)
  floor   - highest "every stat at least X" (each stat raised to min(X, cap)), rest spent like total

  python tools/explore_builds.py            # resumable; writes runs/explore/<POS>.jsonl
"""
from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pbopt import sim, caps as capsmod, optimize  # noqa: E402
from pbopt.meta import Profile  # noqa: E402

OUT = ROOT / "runs" / "explore"
KINDS = ["points", "count", "meta", "total", "low", "floor"]


def sample(pos):
    pr = sim.position_rules(pos)
    return [(f, c, (s[0] if s else "")) for f, c, *s in capsmod.frames_with_caps(pos)
            if (f.wingspan - f.height) in (0, 2, 4) and (f.weight - pr["weight"][0]) % 10 == 0]


# ---------------------------------------------------------------- greedy builds
def _try(s, caps, pos, i):
    if s[i] >= sim.attr_ceiling(caps, i):
        return None
    s2 = list(s)
    s2[i] += 1
    s2 = sim.linkage_fill(s2, caps)
    return s2 if sim.fits(s2, caps, pos) else None


def greedy_total(caps, pos, start=None):
    """Most total stat points: always buy the cheapest point (lowest stat first)."""
    s = sim.linkage_fill(list(start or [25] * sim.N), caps)
    while True:
        best = None
        for i in sorted(range(sim.N), key=lambda j: (s[j] >= sim.TIER_BREAK, s[j])):
            s2 = _try(s, caps, pos, i)
            if s2 is not None:
                best = s2
                break
        if best is None:
            return s
        s = best


def greedy_low(caps, pos):
    """Fewest total stat points while maxed: pour the bar into the stats with the most 90+ room."""
    s = [25] * sim.N
    order = sorted(range(sim.N), key=lambda j: -caps[j])
    for i in order:
        while True:
            s2 = _try(s, caps, pos, i)
            if s2 is None:
                break
            s = s2
    return sim.fill_bar(s, caps, pos)


def best_floor(caps, pos):
    lo, hi, best = 25, 99, None
    while lo <= hi:
        x = (lo + hi) // 2
        s = sim.linkage_fill([min(x, c) for c in caps], caps)
        if sim.fits(s, caps, pos):
            best, lo = (x, s), x + 1
        else:
            hi = x - 1
    x, s = best
    return x, greedy_total(caps, pos, s)


# ---------------------------------------------------------------- MILP builds
_PROFS = {}


def profiles(pos):
    if pos not in _PROFS:
        allb = {b: 1.0 for b in sim.BADGE_NAMES}
        _PROFS[pos] = {
            "points": Profile("x_points", pos, badge_value=allb, points_w=0, attr_w=0.002, takeover_w=0),
            "count": Profile("x_count", pos, badge_value=allb, points_w=0, attr_w=0.002, takeover_w=0,
                             tier_values={"Bronze": 1.0, "Silver": 1.03, "Gold": 1.06, "Diamond": 1.09,
                                          "Amethyst": 1.12}),
            "meta": Profile.load(f"{pos}_meta"),
        }
    return _PROFS[pos]


def row(f, caps, src, kind, stats, extra=None):
    rep = sim.badges(stats, f.pos)
    tiers = [0] * 5
    code = []
    for n in sim.BADGE_NAMES:
        t = rep.unlocked.get(n)
        code.append(str(sim.TIERS.index(t) + 1) if t else "0")
        if t:
            tiers[sim.TIERS.index(t)] += 1
    bar = sim.bar_status(stats, caps, f.pos)
    d = {"pos": f.pos, "h": f.height, "ws": f.wingspan, "w": f.weight, "body": f.body, "anom": f.anomaly,
         "kind": kind, "src": src, "stats": stats, "caps": caps, "total": sum(stats), "min": min(stats),
         "nb": sum(tiers), "bp": rep.badge_points, "tiers": tiers, "bcode": "".join(code),
         "tk": sim.takeovers(stats, f.pos), "maxed": bar.maxed}
    if extra:
        d.update(extra)
    return d


def work(task):
    pos, h, ws, w, body, anom, caps, src = task
    f = sim.Frame(pos, h, ws, w, body, anom)
    out = []
    for kind, prof in profiles(pos).items():
        r = optimize.solve_frame(f, caps, prof, time_limit=8)
        if r.feasible:
            out.append(row(f, caps, src, kind, list(r.stats)))
    out.append(row(f, caps, src, "total", greedy_total(caps, pos)))
    out.append(row(f, caps, src, "low", greedy_low(caps, pos)))
    x, s = best_floor(caps, pos)
    out.append(row(f, caps, src, "floor", s, {"floor": x}))
    return out


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    workers = max(1, (os.cpu_count() or 4) - 2)
    for pos in ["C", "PF", "SF", "SG", "PG"]:
        path = OUT / f"{pos}.jsonl"
        done = set()
        if path.exists():
            for ln in open(path, encoding="utf-8"):
                d = json.loads(ln)
                done.add((d["h"], d["ws"], d["w"], d["body"], d["anom"]))
        tasks = [(pos, f.height, f.wingspan, f.weight, f.body, f.anomaly, list(c), src)
                 for f, c, src in sample(pos) if (f.height, f.wingspan, f.weight, f.body, f.anomaly) not in done]
        print(f"{pos}: {len(tasks)} frames to do ({len(done)} done)", flush=True)
        t0 = time.time()
        with open(path, "a", encoding="utf-8") as fo, ProcessPoolExecutor(workers) as ex:
            for n, rows in enumerate(ex.map(work, tasks, chunksize=4), 1):
                for r in rows:
                    fo.write(json.dumps(r, separators=(",", ":")) + "\n")
                if n % 100 == 0:
                    fo.flush()
                    el = time.time() - t0
                    print(f"{pos}: {n}/{len(tasks)} · {el:.0f}s · ~{el / n * (len(tasks) - n):.0f}s left", flush=True)
    print("ALL DONE", flush=True)


if __name__ == "__main__":
    main()
