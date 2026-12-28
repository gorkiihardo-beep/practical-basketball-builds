"""List the builds handed in through build_lab.py, checked again from the game rules.

  python tools/review_lab.py            # every handed-in build, one block each
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pbopt import caps, sim  # noqa: E402

LAB = ROOT / "runs" / "lab"


def problems(b):
    """Anything wrong with a build, worked out from the rules rather than from what the solver said."""
    f = sim.Frame(*[b["frame"][k] for k in ("pos", "height", "wingspan", "weight", "body", "anomaly")])
    stats = [b["stats"][k] for k in sim.ATTRS]
    cap, src = caps.get(f)
    out = list(sim.validate_build(stats, cap, f.pos))
    r = sim.badges(stats, f.pos)
    if r.badge_points != b["badge_points"]:
        out.append(f"badge points {b['badge_points']} should be {r.badge_points}")
    if sorted(sim.takeovers(stats, f.pos)) != sorted(b["takeovers"]):
        out.append("takeovers differ")
    if src != b["caps_source"]:
        out.append(f"caps are {src}")
    return out


def main():
    seen = {}
    for d in map(json.loads, open(LAB / "submitted.jsonl", encoding="utf-8")):
        b = d["build"]
        key = (tuple(b["frame"].values()), tuple(b["stats"].values()))
        if key in seen:
            print(f"== {b['id']} is the same build as {seen[key]}")
            continue
        seen[key] = b["id"]
        top = {}
        for n, t in b["badges"].items():
            top.setdefault(t, []).append(n)
        bad = problems(b)
        print(f"== {b['id']} \"{d['name']}\" {b['label']} | meta {b['meta_pct']} pts {b['badge_points']} coins {b['coins']} {b['caps_source']}{' | PROBLEM ' + '; '.join(bad) if bad else ''}")
        print("  " + " ".join(f"{k}{v}" for k, v in b["stats"].items()))
        print(f"  A: {', '.join(top.get('Amethyst', []))} | D: {', '.join(top.get('Diamond', []))} | G {len(top.get('Gold', []))} S {len(top.get('Silver', []))} | {', '.join(t for t in b['takeovers'] if t not in ('Resolve', 'Unleash'))}")
    print(len(seen), "different builds")


if __name__ == "__main__":
    main()
