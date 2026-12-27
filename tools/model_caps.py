"""Fit the exact linear cap model for every body of a position and write predictions
for all unmeasured frames to pbopt/data/caps_model/<POS>_<Body>.jsonl.

Usage: python tools/model_caps.py --pos C
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pbopt import capmodel as M, sim  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pos", default="C")
    ap.add_argument("--bodies", default=",".join(sim.BODY_TYPES))
    a = ap.parse_args()
    for body in a.bodies.split(","):
        rows = M.load_rows(a.pos, body)
        if not any(rows.values()):
            print(f"{a.pos}/{body}: no measurements, skipped")
            continue
        t = time.time()
        preds, unc, sus = M.predict_all(a.pos, body)
        p = M.save_predictions(a.pos, body, preds, unc)
        ncells = sum(unc.values())
        print(f"{a.pos}/{body}: measured {sum(len(v) for v in rows.values())}, predicted {len(preds)} "
              f"(fully certified {len(preds) - len([k for k in unc if k in preds])}), "
              f"uncertain cells {ncells} ({ncells / max(1, len(preds) * sim.N):.2%}), "
              f"suspect rows {len(sus)} -> {p.name} [{time.time() - t:.0f}s]", flush=True)
        for s in sorted(sus)[:20]:
            print("   suspect:", s)


if __name__ == "__main__":
    main()
