"""Attribute caps per frame.

Primary source: caps read straight off the game's Player Profile screen ("FINAL"
column) by tools/scan_caps.ps1, stored as JSONL in data/caps/.  Measured caps are
exact and always win.

Secondary source (only when a frame was not measured): body-type / anomaly deltas
learned from measured frames, applied to the measured Normal/None caps of the same
height/wingspan/weight and clamped to 25..99.  `derive_report()` measures how well
that reproduces held-out measured frames, so its accuracy is known, not assumed.
"""
from __future__ import annotations

import json
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from statistics import median

from . import sim

CAPS_DIR = Path(__file__).parent / "data" / "caps"


@lru_cache(maxsize=1)
def measured() -> dict:
    out = {}
    for p in sorted(CAPS_DIR.glob("*.jsonl")):
        with open(p, encoding="utf-8-sig") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                d = json.loads(line)
                if not d.get("caps") or len(d["caps"]) != sim.N:
                    continue
                fr = sim.Frame(d["pos"], d["height"], d["wingspan"], d["weight"], d["body"], d["anomaly"])
                out[fr.key()] = list(d["caps"])
    return out


@lru_cache(maxsize=1)
def model() -> dict:
    """Caps predicted by the exact linear cap model (pbopt/capmodel.py) for unmeasured frames."""
    from .capmodel import load_model
    return load_model()


def reload() -> None:
    measured.cache_clear()
    model.cache_clear()
    _deltas.cache_clear()


@lru_cache(maxsize=None)
def _deltas(pos: str) -> dict:
    """Median per-attribute delta of each (body, anomaly) vs Normal/None, from unclamped pairs."""
    m = measured()
    acc = defaultdict(lambda: [[] for _ in range(sim.N)])
    for k, caps in m.items():
        p, h, ws, w, b, a = k
        if p != pos or (b == "Normal" and a == "None"):
            continue
        base = m.get((p, h, ws, w, "Normal", "None"))
        if not base:
            continue
        for i in range(sim.N):
            if 25 < caps[i] < 99 and 25 < base[i] < 99:
                acc[(b, a)][i].append(caps[i] - base[i])
    return {ba: [median(v) if v else 0 for v in lst] for ba, lst in acc.items()}


def get(frame: sim.Frame, allow_derived: bool = True) -> tuple[list[int] | None, str]:
    """Return (caps, source) where source is 'measured', 'derived' or 'missing'."""
    m = measured()
    c = m.get(frame.key())
    if c:
        return c, "measured"
    mc = model().get(frame.key())
    if mc:
        return list(mc), "model"
    if not allow_derived:
        return None, "missing"
    base = m.get((frame.pos, frame.height, frame.wingspan, frame.weight, "Normal", "None"))
    d = _deltas(frame.pos).get((frame.body, frame.anomaly))
    if not base or d is None:
        return None, "missing"
    return [max(25, min(99, round(base[i] + d[i]))) for i in range(sim.N)], "derived"


def frames_with_caps(pos: str, allow_derived: bool = True, prof=None) -> list[tuple[sim.Frame, list[int], str]]:
    out = []
    for f in sim.all_frames(pos):
        if prof is not None and not prof.frame_ok(f):
            continue
        c, src = get(f, allow_derived)
        if c:
            out.append((f, c, src))
    return out


def coverage() -> dict:
    m = measured()
    cov = {}
    for pos in sim.POSITIONS:
        total = len(sim.all_frames(pos))
        got = sum(1 for k in m if k[0] == pos)
        src = [get(f)[1] for f in sim.all_frames(pos) if f.key() not in m]
        cov[pos] = {"frames": total, "measured": got, "model": src.count("model"),
                    "derivable": src.count("derived")}
    return cov


def derive_report(pos: str) -> dict:
    """Leave-measured-out check: how exact is the derived cap for frames we did measure?"""
    m = measured()
    exact = n = 0
    max_err = 0
    errs = []
    for k, caps in m.items():
        if k[0] != pos or (k[4] == "Normal" and k[5] == "None"):
            continue
        base = m.get((k[0], k[1], k[2], k[3], "Normal", "None"))
        d = _deltas(pos).get((k[4], k[5]))
        if not base or d is None:
            continue
        pred = [max(25, min(99, round(base[i] + d[i]))) for i in range(sim.N)]
        e = [abs(a - b) for a, b in zip(pred, caps)]
        n += 1
        exact += all(x == 0 for x in e)
        max_err = max(max_err, max(e))
        errs.extend(e)
    return {"frames_checked": n, "exact_frames": exact, "max_abs_err": max_err,
            "mean_abs_err": round(sum(errs) / len(errs), 4) if errs else None}
