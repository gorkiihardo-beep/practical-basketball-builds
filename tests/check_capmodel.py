"""Hold-out check of the certified cap model on fully measured Normal/Shooting C frames."""
import random, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pbopt import capmodel as M

if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 16
    rows = M.load_rows("C", "Normal")
    truth = {fr: c for fr, c in rows["Shooting"]}
    random.seed(3)
    rows["Shooting"] = random.sample(rows["Shooting"], n)
    t = time.time()
    pred, unc, sus = M.certify("C", "Normal", rows=rows)
    print(f"{time.time()-t:.0f}s certified:", {g: sum(1 for k in pred if k[0] == g) for g in rows},
          "uncertain:", {g: sum(1 for k in unc if k[0] == g) for g in rows}, "suspects:", sus)
    bad = [(fr, c, truth[fr]) for (g, fr), c in pred.items() if g == "Shooting" and c != truth[fr]]
    print("Shooting certified frames WRONG:", len(bad), bad[:3])
