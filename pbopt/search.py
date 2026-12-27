"""Parallel frame search + persistent research store.

Two stages per profile:
  1. screen  - every frame with known caps, MILP with 1% gap, all cores.
  2. refine  - top-K frames re-solved to 0.01% gap (near-exact optimum).
Results go to SQLite (runs/research.db) so later rounds and agents learn from them.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from . import caps as capsmod
from . import optimize, sim
from .meta import Profile

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "runs" / "research.db"

SCHEMA = """
create table if not exists runs(
  id integer primary key, ts real, pos text, profile text, profile_json text, round integer,
  agent text, note text, frames integer, seconds real);
create table if not exists results(
  run_id integer, rank integer, frame text, label text, score real, badge_points integer,
  stats text, caps text, badges text, takeovers text, detail text, caps_source text, feasible integer,
  primary key(run_id, frame));
create table if not exists journal(
  id integer primary key, ts real, round integer, agent text, model text, kind text, content text);
create index if not exists ix_results_score on results(score desc);
"""


def db() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.executescript(SCHEMA)
    return con


# ------------------------------------------------------------------ worker
_PROF = None
_GAP = 0.01


def _init(prof_dict, gap):
    global _PROF, _GAP
    _PROF = Profile.from_dict(prof_dict)
    _GAP = gap
    import scipy.optimize as so
    orig = so.milp

    def milp_gap(*a, **k):
        k["options"] = {**k.get("options", {}), "mip_rel_gap": _GAP}
        return orig(*a, **k)
    optimize.milp = milp_gap


def _solve(task):
    fkey, caps, src = task
    f = sim.Frame(*fkey)
    r = optimize.solve_frame(f, caps, _PROF)
    d = r.to_dict()
    d["caps_source"] = src
    return d


def _bound(task):
    fkey, caps, src = task
    return optimize.lp_bound(sim.Frame(*fkey), caps, _PROF)


def _pool_map(tasks, prof: Profile, gap: float, workers: int, fn=None):
    fn = fn or _solve
    if workers <= 1 or len(tasks) < 8:
        _init(prof.to_dict(), gap)
        return [fn(t) for t in tasks]
    ex = ProcessPoolExecutor(max_workers=workers, initializer=_init, initargs=(prof.to_dict(), gap))
    try:
        return list(ex.map(fn, tasks, chunksize=max(1, len(tasks) // (workers * 6))))
    finally:
        ex.shutdown(wait=True)


def run(prof: Profile, top: int = 60, screen_gap: float = 0.01, refine_gap: float = 1e-4,
        workers: int | None = None, allow_derived: bool = False, round_no: int = 0,
        agent: str = "engine", note: str = "", frames: list | None = None, save: bool = True,
        lp_keep: int | None = None) -> list[dict]:
    workers = workers or int(os.environ.get("PBOPT_WORKERS", 0)) or max(1, (os.cpu_count() or 2) - 1)
    workers = min(workers, 61)       # Windows limit for ProcessPoolExecutor
    t0 = time.time()
    if frames is None:
        fc = capsmod.frames_with_caps(prof.pos, allow_derived=allow_derived, prof=prof)
    else:
        fc = frames
    tasks = [(f.key(), c, src) for f, c, src in fc]
    if not tasks:
        return []
    # stage 0: LP-relaxation bound on every frame, keep the most promising slice
    if lp_keep is None:
        lp_keep = max(150, int(len(tasks) * 0.04))
    if len(tasks) > lp_keep:
        bounds = _pool_map(tasks, prof, screen_gap, workers, fn=_bound)
        order = sorted(range(len(tasks)), key=lambda i: -bounds[i])
        tasks = [tasks[i] for i in order[:lp_keep] if bounds[i] != float("-inf")]
        if not tasks:
            return []
    screened = _pool_map(tasks, prof, screen_gap, workers)
    screened = [r for r in screened if r["score"] != float("-inf")]
    screened.sort(key=lambda r: (r["feasible"], r["score"]), reverse=True)
    head = screened[:top]
    by_key = {tuple(r["frame"].values()): r for r in head}
    refine_tasks = [(k, list(r["caps"].values()), r["caps_source"]) for k, r in by_key.items()]
    refined = _pool_map(refine_tasks, prof, refine_gap, workers)
    final = refined + screened[top:]
    final.sort(key=lambda r: (r["feasible"], r["score"]), reverse=True)
    secs = time.time() - t0
    if save:
        save_run(prof, final, round_no, agent, note, len(tasks), secs)
    return final


def save_run(prof: Profile, results: list[dict], round_no: int, agent: str, note: str, nframes: int,
             secs: float, keep: int = 300) -> int:
    con = db()
    cur = con.execute("insert into runs(ts,pos,profile,profile_json,round,agent,note,frames,seconds) values(?,?,?,?,?,?,?,?,?)",
                      (time.time(), prof.pos, prof.name, json.dumps(prof.to_dict()), round_no, agent, note, nframes, secs))
    rid = cur.lastrowid
    for rank, r in enumerate(results[:keep], 1):
        con.execute("insert or replace into results values(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (rid, rank, json.dumps(r["frame"]), r["label"], r["score"], r["badge_points"],
                     json.dumps(r["stats"]), json.dumps(r["caps"]), json.dumps(r["badges"]),
                     json.dumps(r["takeovers"]), json.dumps(r["detail"]), r.get("caps_source"), int(r["feasible"])))
    con.commit()
    con.close()
    return rid


def journal(round_no: int, agent: str, model: str, kind: str, content) -> None:
    con = db()
    con.execute("insert into journal(ts,round,agent,model,kind,content) values(?,?,?,?,?,?)",
                (time.time(), round_no, agent, model, kind,
                 content if isinstance(content, str) else json.dumps(content)))
    con.commit()
    con.close()


def rescore(results: list[dict], prof: Profile) -> list[dict]:
    """Re-score stored builds under another profile (cross-profile robustness)."""
    from .meta import score
    out = []
    for r in results:
        stats = [r["stats"][k] for k in sim.ATTRS]
        s = score(stats, r["frame"]["pos"], prof)
        out.append({**r, "cross_score": s.total})
    return out
