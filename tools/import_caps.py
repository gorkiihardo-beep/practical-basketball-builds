"""Merge raw scan output (JSONL from scan_caps.ps1) into pbopt/data/caps/<POS>.jsonl.

Usage: python tools/import_caps.py scan1.jsonl [scan2.jsonl ...]
Failed reads (caps null) are dropped; later scans of the same frame win.
Conflicting re-reads of one frame are reported (they indicate an OCR problem).
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pbopt import sim  # noqa: E402

CAPS_DIR = ROOT / "pbopt" / "data" / "caps"


def main(paths):
    CAPS_DIR.mkdir(parents=True, exist_ok=True)
    store = {}
    for p in sorted(CAPS_DIR.glob("*.jsonl")):
        for ln in open(p, encoding="utf-8-sig"):
            if ln.strip():
                d = json.loads(ln)
                store[(d["pos"], d["height"], d["wingspan"], d["weight"], d["body"], d["anomaly"])] = d["caps"]
    added = conflicts = bad = 0
    for path in paths:
        for ln in open(path, encoding="utf-8-sig"):
            if not ln.strip():
                continue
            d = json.loads(ln)
            c = d.get("caps")
            f = sim.Frame(d["pos"], d["height"], d["wingspan"], d["weight"], d["body"], d["anomaly"])
            if not c or len(c) != sim.N or not sim.valid_frame(f) or not all(25 <= v <= 99 for v in c):
                bad += 1
                continue
            k = f.key()
            if k in store and store[k] != c:
                conflicts += 1
                print("conflict", f.label(), store[k], c)
            elif k not in store:
                added += 1
            store[k] = c
    by_pos = {}
    for k, c in store.items():
        by_pos.setdefault(k[0], []).append((k, c))
    for pos, rows in by_pos.items():
        with open(CAPS_DIR / f"{pos}.jsonl", "w", encoding="utf-8") as f:
            for k, c in sorted(rows):
                f.write(json.dumps({"pos": k[0], "height": k[1], "wingspan": k[2], "weight": k[3],
                                    "body": k[4], "anomaly": k[5], "caps": c}) + "\n")
    print(f"added {added}, conflicts {conflicts}, skipped {bad}; totals:",
          {p: len(r) for p, r in by_pos.items()})


if __name__ == "__main__":
    main(sys.argv[1:])
