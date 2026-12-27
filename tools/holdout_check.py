"""Independent accuracy check of the cap model.

  python tools/holdout_check.py pick --pos C --n 4 --out runs/holdout_C.txt   # random unmeasured frames
  python tools/scan_caps.py --pos C --list runs/holdout_C.txt --out runs/scans/C_holdout.jsonl
  python tools/holdout_check.py compare --scan runs/scans/C_holdout.jsonl

The holdout scan file is NOT imported into the measured set until after the comparison.
"""
import argparse
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pbopt import capmodel as M, sim  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["pick", "compare"])
    ap.add_argument("--pos", default="C")
    ap.add_argument("--n", type=int, default=4, help="frames per (body, anomaly)")
    ap.add_argument("--out", default="runs/holdout_C.txt")
    ap.add_argument("--scan", default="runs/scans/C_holdout.jsonl")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    model = M.load_model()
    if a.cmd == "pick":
        rnd = random.Random(a.seed)
        lines = []
        for b in sim.BODY_TYPES:
            for an in sim.position_rules(a.pos)["anomalies"]:
                keys = [k for k in model if k[0] == a.pos and k[4] == b and k[5] == an]
                for k in rnd.sample(keys, min(a.n, len(keys))):
                    lines.append(f"{a.pos},{k[1]},{k[2]},{k[3]},{b},{an}")
        lines.sort(key=lambda s: (sim.BODY_TYPES.index(s.split(",")[4]), s))
        Path(a.out).write_text("\n".join(lines) + "\n")
        print(len(lines), "holdout frames ->", a.out)
    else:
        n = exact = cells = bad = worst = 0
        for ln in open(a.scan, encoding="utf-8"):
            d = json.loads(ln)
            if not d.get("caps"):
                continue
            k = (d["pos"], d["height"], d["wingspan"], d["weight"], d["body"], d["anomaly"])
            if k not in model:
                continue
            e = [abs(x - y) for x, y in zip(model[k], d["caps"])]
            n += 1; exact += max(e) == 0; cells += len(e); bad += sum(x > 0 for x in e); worst = max(worst, max(e))
            if max(e):
                print("  miss", k, [(sim.ATTRS[i], model[k][i], d["caps"][i]) for i in range(sim.N) if e[i]])
        print(f"holdout frames {n}: fully exact {exact}; cell errors {bad}/{cells} "
              f"({bad / max(1, cells):.2%}), worst {worst}")


if __name__ == "__main__":
    main()
