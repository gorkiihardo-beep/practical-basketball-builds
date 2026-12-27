"""Simulate adaptive scanning of one anomaly group using measured data as the oracle."""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pbopt import capmodel as M

def design(pos):
    from pbopt import sim
    pr = sim.position_rules(pos); h0, h1 = pr["height"]; w0, w1 = pr["weight"]; hm=(h0+h1)//2; wm=(w0+w1)//2//5*5
    return [(h, h + o, w) for h in (h0, hm, h1) for o in (0, 5) for w in (w0, w1)]

def pick(unc, g, k):
    c = sorted(((n, fr) for (gg, fr), n in unc.items() if gg == g), key=lambda t: (-t[0], t[1]))
    out, used = [], set()
    for n, fr in c:                     # spread: at most one pick per (h, ws) per round
        if (fr[0], fr[1]) in used: continue
        out.append(fr); used.add((fr[0], fr[1]))
        if len(out) == k: break
    return out

if __name__ == "__main__":
    g = sys.argv[1] if len(sys.argv) > 1 else "Shooting"
    k = int(sys.argv[2]) if len(sys.argv) > 2 else 8
    rows = M.load_rows("C", "Normal")
    truth = {fr: c for fr, c in rows[g]}
    rows["Agility"] = []          # pretend unknown, isolates g
    rows[g] = [(fr, truth[fr]) for fr in design("C")]
    for rnd in range(30):
        t = time.time()
        pred, unc, sus = M.certify("C", "Normal", rows=rows)
        ug = {fr: n for (gg, fr), n in unc.items() if gg == g}
        wrong = sum(1 for (gg, fr), c in pred.items() if gg == g and c != truth[fr])
        print(f"round {rnd}: measured {len(rows[g])}, certified {sum(1 for x in pred if x[0]==g)}, "
              f"uncertain frames {len(ug)} cells {sum(ug.values())}, WRONG {wrong}, {time.time()-t:.0f}s", flush=True)
        if not ug: break
        rows[g] += [(fr, truth[fr]) for fr in pick(unc, g, k)]
