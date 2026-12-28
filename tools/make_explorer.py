"""Bundle runs/explore/*.jsonl into one standalone HTML spreadsheet + charts: reports/Build_Explorer.html"""
from __future__ import annotations

import base64
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pbopt import sim  # noqa: E402

KINDS = ["points", "count", "meta", "total", "low", "floor"]


def ui_inline() -> str:
    """The shared theme and badge icons packed into the page, so the report also opens straight from disk."""
    assets = ROOT / "pbopt" / "web" / "assets"
    mime = {".png": "image/png", ".jpg": "image/jpeg", ".woff2": "font/woff2"}

    def uri(p: Path) -> str:
        return f"data:{mime[p.suffix]};base64,{base64.b64encode(p.read_bytes()).decode()}"
    css = re.sub(r"url\(([\w/.-]+)\)", lambda m: f"url({uri(assets / m[1])})", (assets / "ui.css").read_text(encoding="utf-8"))
    icons = {}
    for n in sim.BADGE_NAMES:
        p = assets / "badges" / (re.sub(r"[^a-z]+", "-", n.lower()).strip("-") + ".png")
        if p.exists():
            icons[n] = uri(p)
    js = (assets / "ui.js").read_text(encoding="utf-8")
    return f"<style>{css}</style>\n<script>window.BADGE_ICONS={json.dumps(icons)};\n{js}</script>"


def main():
    rows, tk_names, seen = [], [], set()
    for pos in sim.POSITIONS:
        p = ROOT / "runs" / "explore" / f"{pos}.jsonl"
        if not p.exists():
            continue
        for ln in open(p, encoding="utf-8"):
            try:
                d = json.loads(ln)
            except json.JSONDecodeError:
                continue
            key = (d["pos"], d["h"], d["ws"], d["w"], d["body"], d["anom"], d["kind"])
            if key in seen:
                continue
            seen.add(key)
            tks = []
            for t in d["tk"]:
                if t not in tk_names:
                    tk_names.append(t)
                tks.append(tk_names.index(t))
            rows.append([sim.POSITIONS.index(d["pos"]), d["h"], d["ws"], d["w"], sim.BODY_TYPES.index(d["body"]),
                         d["anom"], KINDS.index(d["kind"]), 1 if d["src"] == "measured" else 0,
                         "".join(f"{v:02d}" for v in d["stats"]), "".join(f"{v:02d}" for v in d["caps"]),
                         d["total"], d["min"], d["nb"], d["bp"], d["tiers"], d["bcode"], tks, d.get("floor", 0),
                         1 if d["maxed"] else 0])
    meta = {"positions": sim.POSITIONS, "posNames": sim.POSITION_NAMES, "bodies": sim.BODY_TYPES,
            "kinds": KINDS, "attrs": [{"key": k, "name": sim.NAMES[k], "cat": sim.CATEGORY[k]} for k in sim.ATTRS],
            "badges": [{"name": n, "cat": sim.badge_category(n)} for n in sim.BADGE_NAMES],
            "tiers": sim.TIERS, "takeovers": tk_names, "tierBreak": sim.TIER_BREAK, "tier2w": sim.TIER2_W, "coins": sim.coin_table()}
    tpl = (ROOT / "tools" / "explorer_template.html").read_text(encoding="utf-8")
    html = tpl.replace("<!--UI-->", ui_inline()).replace("/*__META__*/null", json.dumps(meta)).replace("/*__ROWS__*/[]", json.dumps(rows, separators=(",", ":")))
    out = ROOT / "reports" / "Build_Explorer.html"
    out.parent.mkdir(exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(f"{len(rows)} builds -> {out} ({out.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
