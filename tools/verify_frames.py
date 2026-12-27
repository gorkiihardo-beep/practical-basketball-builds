"""List the frames of top-ranked results whose caps came from the model (not measured),
so they can be read exactly from the game before final results are reported.

  python tools/verify_frames.py --pos C --top 60 --out runs/verify_C.txt
  python tools/scan_caps.py --pos C --list runs/verify_C.txt --out runs/scans/C_verify.jsonl
  python tools/import_caps.py runs/scans/C_verify.jsonl
"""
import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pbopt import caps as C, sim  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pos", default="C")
    ap.add_argument("--top", type=int, default=60, help="top results per run")
    ap.add_argument("--since", type=float, default=0, help="only runs with ts >= this")
    ap.add_argument("--out", default="runs/verify_C.txt")
    a = ap.parse_args()
    con = sqlite3.connect(ROOT / "runs" / "research.db")
    runs = [r[0] for r in con.execute("select id from runs where pos=? and ts>=?", (a.pos, a.since))]
    m = C.measured()
    want = set()
    for rid in runs:
        for (fr,) in con.execute("select frame from results where run_id=? order by score desc limit ?", (rid, a.top)):
            d = json.loads(fr)
            k = (d["pos"], d["height"], d["wingspan"], d["weight"], d["body"], d["anomaly"])
            if k not in m:
                want.add(k)
    lines = sorted(f"{k[0]},{k[1]},{k[2]},{k[3]},{k[4]},{k[5]}" for k in want)
    lines.sort(key=lambda s: (sim.BODY_TYPES.index(s.split(",")[4]), s.split(",")[5], s))
    Path(a.out).write_text("\n".join(lines) + ("\n" if lines else ""))
    print(len(lines), "unmeasured top frames ->", a.out)


if __name__ == "__main__":
    main()
