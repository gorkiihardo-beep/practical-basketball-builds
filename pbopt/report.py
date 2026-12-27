"""Research report: champions, leaderboards, findings, full build sheets (Markdown + HTML)."""
from __future__ import annotations

import html
import json
import time
from pathlib import Path

from . import caps as capsmod
from . import sim

ROOT = Path(__file__).resolve().parent.parent
REPORTS = ROOT / "reports"
TIER_ABBR = {"A": "Amethyst", "D": "Diamond", "G": "Gold", "S": "Silver", "B": "Bronze"}


def build_sheet_md(c: dict) -> str:
    st = c["stats"]
    fk = c["frame_key"]
    f = sim.Frame(**fk)
    caps, _ = capsmod.get(f)
    lines = [f"**{c['frame']}**  ·  badge points **{c['badge_points']}**  ·  meta {c['meta_score']}  ·  "
             f"priority {c['priority_score']}  ·  caps: {c.get('caps_source', 'measured')}", ""]
    for cat in ("Finishing", "Shooting", "Playmaking", "Defense", "Physicals"):
        keys = [k for k in sim.ATTRS if sim.CATEGORY[k] == cat]
        lines.append(f"- *{cat}*: " + ", ".join(
            f"{sim.NAMES[k]} {st[k]}" + (f"/{caps[sim.IDX[k]]}" if caps else "") for k in keys))
    by_tier = {}
    for n, t in c["badges"].items():
        by_tier.setdefault(TIER_ABBR[t], []).append(n)
    lines.append("- *Badges*: " + "; ".join(f"{t}: {', '.join(sorted(v))}" for t, v in
                                            sorted(by_tier.items(), key=lambda kv: -sim.TIER_COST[kv[0]])))
    lines.append("- *Takeovers*: " + ", ".join(["Unleash", "Resolve"] + c["takeovers"]))
    return "\n".join(lines)


def write_report(tag: str = "C_C_speed_dunk_shoot") -> Path:
    from .research.loop import STATE_DIR
    sp = STATE_DIR / tag / "state.json"
    if not sp.exists():
        raise SystemExit(f"no research state for {tag}")
    d = json.loads(sp.read_text(encoding="utf-8"))
    pool = list(d["pool"].values())
    roles = sorted({k for c in pool for k in c.get("role_scores", {})})
    best = {k: max(c.get("role_scores", {}).get(k, 0) for c in pool) or 1 for k in roles}
    for c in pool:
        c["robust"] = round(100 * sum(c.get("role_scores", {}).get(k, 0) / best[k] for k in roles) / max(1, len(roles)), 2)
    by_rob = sorted(pool, key=lambda c: -c["robust"])[:10]
    by_meta = sorted(pool, key=lambda c: -c["meta_score"])[:15]
    by_prio = sorted(pool, key=lambda c: -c["priority_score"])[:15]
    pos = pool[0]["frame_key"]["pos"] if pool else "C"
    cov = capsmod.coverage().get(pos, {})
    md = [f"# Practical Basketball build research: {tag}", "",
          f"Generated {time.strftime('%Y-%m-%d %H:%M')} · rounds completed: {d['round']} · candidate builds in pool: "
          f"{len(pool)} · measured cap frames for {pos}: {cov.get('measured')} / {cov.get('frames')}", ""]
    md += ["## Champions (Opus verdict)", ""]
    for i, c in enumerate(d.get("champions", []), 1):
        md += [f"### {i}. {c['frame']}", "", f"> {c.get('verdict', '')}", "", build_sheet_md(c), ""]
    md += ["## Leaderboard: overall meta score", "", "| # | frame | meta | priority | BP | SP | SD | 3P | MR | takeovers |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for i, c in enumerate(by_meta, 1):
        s = c["stats"]
        md.append(f"| {i} | {c['frame']} | {c['meta_score']} | {c['priority_score']} | {c['badge_points']} | {s['SP']} | "
                  f"{s['SD']} | {s['3P']} | {s['MR']} | {', '.join(c['takeovers'])} |")
    md += ["", "## Leaderboard: priority (speed + standing dunk + shooting)", "",
           "| # | frame | priority | meta | BP | SP | SD | 3P | MR | takeovers |", "|---|---|---|---|---|---|---|---|---|---|"]
    for i, c in enumerate(by_prio, 1):
        s = c["stats"]
        md.append(f"| {i} | {c['frame']} | {c['priority_score']} | {c['meta_score']} | {c['badge_points']} | {s['SP']} | "
                  f"{s['SD']} | {s['3P']} | {s['MR']} | {', '.join(c['takeovers'])} |")
    md += ["", "## Leaderboard: robustness (average % of best across all role profiles: " + ", ".join(roles) + ")", "",
           "| # | frame | robust | meta | priority | BP | SP | SD | 3P | MR |", "|---|---|---|---|---|---|---|---|---|---|"]
    for i, c in enumerate(by_rob, 1):
        s = c["stats"]
        md.append(f"| {i} | {c['frame']} | {c['robust']} | {c['meta_score']} | {c['priority_score']} | {c['badge_points']} | "
                  f"{s['SP']} | {s['SD']} | {s['3P']} | {s['MR']} |")
    maps = sorted((ROOT / "runs").glob(f"tradeoff_{pos}_*.json"))
    if maps:
        from .tradeoff import to_markdown
        md += ["", "## Trade-off maps (exact, every measured frame)", ""]
        for mp in maps:
            md += [to_markdown(json.loads(mp.read_text(encoding="utf-8"))), ""]
    md += ["", "## Findings", ""] + [f"- {x}" for x in d.get("findings", [])]
    if d.get("meta_history"):
        md += ["", "## Meta-model revisions (learned)", ""] + [f"- round {h['round']}: `{json.dumps(h['changes'])}`"
                                                               for h in d["meta_history"]]
    if d.get("directives"):
        md += ["", "## Next directives", ""] + [f"- {x}" for x in d["directives"]]
    md += ["", "## How to read this", "",
           "- Every build obeys the game's rules exactly: caps of the frame, linked attributes, bar maxed "
           "(1 per point to 89, 3 above), badge tiers and takeover requirements.",
           "- *meta* = canonical meta score (badge quality + badge points + attribute curve + best takeover); "
           "*priority* = same model with the speed / standing dunk / shooting emphasis.",
           "- Numbers after `/` are the frame's caps, read from the game's Player Profile screen."]
    REPORTS.mkdir(exist_ok=True)
    mdp = REPORTS / f"{tag}.md"
    mdp.write_text("\n".join(md), encoding="utf-8")
    body = "\n".join(_md_to_html(md))
    (REPORTS / f"{tag}.html").write_text(
        "<!DOCTYPE html><html><head><meta charset='utf-8'><title>Build research</title><style>"
        "body{font-family:Segoe UI,system-ui,sans-serif;max-width:1100px;margin:2em auto;padding:0 1em;"
        "background:#111317;color:#e6e6e6;line-height:1.45}table{border-collapse:collapse;font-size:13px}"
        "td,th{border:1px solid #333;padding:3px 7px}th{background:#1d2128}h1,h2,h3{color:#fff}"
        "blockquote{border-left:3px solid #6aa0ff;margin:0;padding:.3em 1em;color:#bcd}code{color:#9fd}"
        "</style></head><body>" + body + "</body></html>", encoding="utf-8")
    return mdp


def _md_to_html(lines):
    out, in_table = [], False
    for ln in lines:
        if ln.startswith("|"):
            cells = [c.strip() for c in ln.strip("|").split("|")]
            if set("".join(cells)) <= set("-"):
                continue
            if not in_table:
                out.append("<table>")
                in_table = True
                out.append("<tr>" + "".join(f"<th>{html.escape(c)}</th>" for c in cells) + "</tr>")
            else:
                out.append("<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in cells) + "</tr>")
            continue
        if in_table:
            out.append("</table>")
            in_table = False
        e = html.escape(ln)
        e = e.replace("**", "")
        if ln.startswith("### "):
            out.append(f"<h3>{e[4:]}</h3>")
        elif ln.startswith("## "):
            out.append(f"<h2>{e[3:]}</h2>")
        elif ln.startswith("# "):
            out.append(f"<h1>{e[2:]}</h1>")
        elif ln.startswith("&gt; "):
            out.append(f"<blockquote>{e[5:]}</blockquote>")
        elif ln.startswith("- "):
            out.append(f"<div>• {e[2:]}</div>")
        elif ln:
            out.append(f"<p>{e}</p>")
    if in_table:
        out.append("</table>")
    return out
