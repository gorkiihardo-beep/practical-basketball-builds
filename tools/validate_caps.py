"""Sanity-check scanned caps: stale reads and implausible jumps along each weight sweep.

Caps move smoothly with weight (5 lb steps), so a frame identical to its neighbour on all 22
attributes, or a jump of more than MAX_STEP on one attribute, is flagged for re-scan.
Usage: python tools/validate_caps.py runs/scans/C_full.jsonl [--write-list bad.txt]
"""
import json
import sys
from collections import defaultdict

MAX_STEP = 5


def main(path, out=None):
    rows = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
    seq = defaultdict(dict)
    for d in rows:
        if d.get("caps"):
            seq[(d["pos"], d["height"], d["wingspan"], d["body"], d["anomaly"])][d["weight"]] = d["caps"]
    bad = set()
    dup = jump = 0
    for k, byw in seq.items():
        ws = sorted(byw)
        for a, b in zip(ws, ws[1:]):
            if b - a != 5:
                continue
            ca, cb = byw[a], byw[b]
            if ca == cb:
                dup += 1
                bad.add(k + (b,))
            elif max(abs(x - y) for x, y in zip(ca, cb)) > MAX_STEP:
                jump += 1
                bad.add(k + (b,))
                bad.add(k + (a,))
    print(f"{len(rows)} rows, {sum(len(v) for v in seq.values())} frames; identical neighbours {dup}, jumps {jump}")
    if out:
        with open(out, "w") as f:
            for pos, h, ws_, body, anom, w in sorted(bad):
                f.write(f"{pos},{h},{ws_},{w},{body},{anom}\n")
        print("flagged", len(bad), "->", out)
    return bad


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[3] if len(sys.argv) > 3 and sys.argv[2] == "--write-list" else None)
