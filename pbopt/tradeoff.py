"""Trade-off map: the best meta build at each (Speed floor, Standing Dunk floor), optionally with a
shooting requirement.  It answers "how fast and how high-dunking can a strong Center be?" exactly:
every cell is a full search over every measured frame.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import search, sim
from .meta import Profile

ROOT = Path(__file__).resolve().parent.parent


def tradeoff_map(base: str = "C_meta", sp_floors=(70, 74, 78, 82, 85), sd_floors=(80, 85, 90, 95, 99),
                 shooting: dict | None = None, tag: str = "C_sp_sd", workers: int | None = None) -> dict:
    prof0 = Profile.load(base)
    path = ROOT / "runs" / f"tradeoff_{tag}.json"
    part = ROOT / "runs" / f"tradeoff_{tag}.partial.json"
    cells = json.loads(part.read_text(encoding="utf-8")) if part.exists() else {}

    def out_dict():
        return {"base": base, "shooting": shooting, "sp_floors": list(sp_floors),
                "sd_floors": list(sd_floors), "cells": cells}
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    for sp in sp_floors:
        for sd in sd_floors:
            if f"{sp},{sd}" in cells:
                continue
            p = prof0.derive(f"map_{tag}_SP{sp}_SD{sd}")
            p.min_stats = {**prof0.min_stats, "SP": sp, "SD": sd}
            if shooting:
                p.min_badges = {**prof0.min_badges, **shooting}
            res = [r for r in search.run(p, top=8, workers=workers, note=f"tradeoff {tag}") if r["feasible"]]
            if not res:
                cells[f"{sp},{sd}"] = None
                print(f"SP>={sp} SD>={sd}: infeasible")
                part.write_text(json.dumps(cells), encoding="utf-8")
                continue
            r = res[0]
            cells[f"{sp},{sd}"] = {"score": r["score"], "label": r["label"], "frame": r["frame"],
                                   "stats": r["stats"], "badge_points": r["badge_points"],
                                   "badges": r["badges"], "takeovers": r["takeovers"]}
            print(f"SP>={sp} SD>={sd}: {r['score']:.1f} {r['label']} BP {r['badge_points']} "
                  f"3P {r['stats']['3P']} MR {r['stats']['MR']}", flush=True)
            part.write_text(json.dumps(cells), encoding="utf-8")
    out = out_dict()
    path.write_text(json.dumps(out, indent=1), encoding="utf-8")
    part.unlink(missing_ok=True)
    return out


def to_markdown(m: dict) -> str:
    sp, sd = m["sp_floors"], m["sd_floors"]
    lines = [f"Best `{m['base']}` score with Speed >= row and Standing Dunk >= column"
             + (f", plus {m['shooting']}" if m.get("shooting") else "") + ":", "",
             "| SP \\ SD | " + " | ".join(str(x) for x in sd) + " |", "|---|" + "---|" * len(sd)]
    for a in sp:
        row = []
        for b in sd:
            c = m["cells"].get(f"{a},{b}")
            row.append("—" if not c else f"{c['score']:.0f} ({sim.fmt_height(c['frame']['height'])} "
                                         f"{c['frame']['weight']} {c['frame']['body']}/{c['frame']['anomaly']})")
        lines.append(f"| {a} | " + " | ".join(row) + " |")
    return "\n".join(lines)
