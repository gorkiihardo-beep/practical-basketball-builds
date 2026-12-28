"""Test build ideas from the command line with the exact solver, and hand in the good ones.

  python tools/build_lab.py info C
  python tools/build_lab.py try C --who me --idea "fast rim runner" --min SP=80,SD=90 --badges "Rim Saver=Gold" --prio SP,SD
  python tools/build_lab.py submit C --who me --id C-0012 --name "Rim Runner" --why "..."

Only frames whose caps were read from the game are searched, unless --all-frames is given.
Everything is saved in runs/lab/, one file per person.  At most SLOTS searches run at once.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("PBOPT_WORKERS", "2")
from pbopt import caps, meta, search, sim, webapp  # noqa: E402

LAB = ROOT / "runs" / "lab"
SLOTS = 6


class Slot:
    """Wait for one of SLOTS lock files, so many callers cannot overload the computer."""

    def __enter__(self):
        import msvcrt
        LAB.mkdir(parents=True, exist_ok=True)
        while True:
            for i in range(SLOTS):
                f = open(LAB / f"slot{i}.lock", "a+")
                try:
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                    self.f = f
                    return self
                except OSError:
                    f.close()
            time.sleep(0.5)

    def __exit__(self, *a):
        self.f.close()


def pairs(text, conv):
    out = {}
    for p in (text or "").split(","):
        if p.strip():
            k, v = p.split("=")
            out[k.strip()] = conv(v.strip())
    return out


def names(text):
    return [x.strip() for x in (text or "").split(",") if x.strip()]


def span(text):
    return [int(x) for x in text.split("-")] if text else None


def meta_best(pos):
    """Best meta score at this position (from the stored exploration), as a yardstick."""
    f = LAB / "meta_best.json"
    if not f.exists():
        LAB.mkdir(parents=True, exist_ok=True)
        best = {}
        for p in sim.POSITIONS:
            prof = meta.Profile.load(f"{p}_meta")
            best[p] = max(meta.score(d["stats"], p, prof).total for d in map(json.loads, open(ROOT / "runs" / "explore" / f"{p}.jsonl", encoding="utf-8"))
                          if d["kind"] == "meta")
        f.write_text(json.dumps(best))
    return json.loads(f.read_text())[pos]


def describe(b):
    st = b["stats"]
    by = {}
    for n, t in b["badges"].items():
        by.setdefault(t, []).append(n)
    lines = [f"[{b['id']}] {b['label']}  caps {b['caps_source']}",
             f"  meta {b['meta_pct']}%  badge points {b['badge_points']}  coins to 85 {b['coins']:,}  takeovers: {', '.join(b['takeovers'])}",
             "  " + " ".join(f"{k}{st[k]}" for k in sim.ATTRS)]
    lines += [f"  {t}: {', '.join(sorted(by[t]))}" for t in reversed(sim.TIERS) if t in by]
    return "\n".join(lines)


def cmd_info(a):
    p = sim.position_rules(a.pos)
    print(f"{a.pos}: height {p['height'][0]}-{p['height'][1]} inches, wingspan = height + {p['wingspanOverHeight'][0]}..{p['wingspanOverHeight'][1]}, weight {p['weight'][0]}-{p['weight'][1]}")
    print("bodies:", ", ".join(sim.BODY_TYPES), "| anomalies:", ", ".join(p["anomalies"]))
    print("stats:", ", ".join(f"{k}={sim.NAMES[k]}" for k in sim.ATTRS))
    m = [c for k, c in caps.measured().items() if k[0] == a.pos]
    print("highest caps:", ", ".join(f"{k} {max(c[i] for c in m)}" for i, k in enumerate(sim.ATTRS)))
    print("badges (what each tier needs):")
    for n, b in sim.BADGES.items():
        if not b.get("pointsOnly"):
            print(f"  {n}: " + "; ".join(f"{t} " + " or ".join("+".join(f"{k}{v}" for k, v in r.items()) for r in b["tiers"][t])
                                          for t in ("Silver", "Gold", "Diamond", "Amethyst") if b["tiers"].get(t)))
    print("takeovers:", ", ".join(r["name"] for r in sim.TAKEOVERS if sim.takeover_allowed(r, a.pos)))


def cmd_try(a):
    req = {"pos": a.pos, "min_stats": pairs(a.min, int), "min_badges": pairs(a.badges, str), "priority": names(a.prio),
           "maximize": names(a.max), "low": names(a.low), "takeover": a.takeover, "top": a.top,
           "filters": {k: v for k, v in {"height": span(a.height), "weight": span(a.weight), "body": names(a.body),
                                         "anomaly": names(a.anomaly)}.items() if v}}
    known = set(sim.ATTRS)
    bad = [k for k in [*req["min_stats"], *req["priority"], *req["maximize"], *req["low"]] if k not in known]
    bad += [n for n, t in req["min_badges"].items() if n not in sim.BADGES or t not in sim.TIERS]
    if bad:
        sys.exit(f"unknown stat or badge: {bad}. Run: python tools/build_lab.py info {a.pos}")
    if not a.all_frames:
        every = caps.frames_with_caps
        caps.frames_with_caps = lambda *x, **k: [r for r in every(*x, **k) if r[2] == "measured"]
    run = search.run
    search.run = lambda *x, **k: run(*x, **{**k, "lp_keep": a.keep})
    job: dict = {}
    with Slot():
        t = time.time()
        webapp.solve(req, job)
    res = job["result"]
    log = LAB / f"{a.who}.jsonl"
    n = sum(1 for _ in open(log, encoding="utf-8")) if log.exists() else 0
    prof, best = meta.Profile.load(f"{a.pos}_meta"), meta_best(a.pos)
    out = []
    for i, b in enumerate(res["builds"]):
        stats = [b["stats"][k] for k in sim.ATTRS]
        b.update(id=f"{a.who}-{n + 1}.{i + 1}", coins=sim.coins_to_finish(stats),
                 meta_pct=round(100 * meta.score(stats, a.pos, prof).total / best, 1))
        out.append(b)
        print(describe(b))
    if not out:
        print("NO BUILD:", " ".join(res["why"]))
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps({"who": a.who, "idea": a.idea, "req": req, "why_not": res["why"], "builds": out, "seconds": round(time.time() - t, 1)}) + "\n")
    print(f"({job['frames']} frames, {time.time() - t:.0f}s)")


def cmd_submit(a):
    for line in open(LAB / f"{a.who}.jsonl", encoding="utf-8"):
        d = json.loads(line)
        for b in d["builds"]:
            if b["id"] == a.id:
                with open(LAB / "submitted.jsonl", "a", encoding="utf-8") as f:
                    f.write(json.dumps({"who": a.who, "name": a.name, "why": a.why, "idea": d["idea"], "req": d["req"], "build": b}) + "\n")
                return print("submitted", a.id, a.name)
    sys.exit(f"no build {a.id} in your log")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(required=True)
    p = sp.add_parser("info"); p.add_argument("pos", choices=sim.POSITIONS); p.set_defaults(fn=cmd_info)
    p = sp.add_parser("try"); p.add_argument("pos", choices=sim.POSITIONS); p.set_defaults(fn=cmd_try)
    p.add_argument("--who", required=True); p.add_argument("--idea", required=True)
    for k in ("min", "badges", "prio", "max", "low", "takeover", "height", "weight", "body", "anomaly"):
        p.add_argument("--" + k)
    p.add_argument("--top", type=int, default=3); p.add_argument("--keep", type=int, default=60)
    p.add_argument("--all-frames", action="store_true")
    p = sp.add_parser("submit"); p.add_argument("pos", choices=sim.POSITIONS); p.set_defaults(fn=cmd_submit)
    for k in ("who", "id", "name", "why"):
        p.add_argument("--" + k, required=True)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
