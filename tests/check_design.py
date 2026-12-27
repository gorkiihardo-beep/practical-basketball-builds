"""Real-data validation of the sparse design: train Normal/<anomaly> on design frames only
(other anomalies full), predict that anomaly's non-design measured frames."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from pbopt import capmodel as M, sim

if __name__ == "__main__":
    g = sys.argv[1] if len(sys.argv) > 1 else "Agility"
    from scan_caps import design_frames
    lines, sweeps = design_frames("C")
    rows = M.load_rows("C", "Normal")
    isd = lambda fr: (fr[0], fr[1] - fr[0]) in lines or fr[2] in sweeps
    hold = {fr: c for fr, c in rows[g] if not isd(fr)}
    rows[g] = [(fr, c) for fr, c in rows[g] if isd(fr)]
    pred, unc, sus = M.certify("C", "Normal", rows=rows)
    est = M.certify.last_estimates
    n = bad = worst = cert_wrong = 0
    for fr, c in hold.items():
        for i in range(sim.N):
            p = est[i].get((g, fr))
            if p is None: continue
            n += 1; e = abs(p - c[i]); bad += e > 0; worst = max(worst, e)
        if (g, fr) in pred and pred[(g, fr)] != c: cert_wrong += 1
    print(f"{g}: design rows {len(rows[g])}, holdout frames {len(hold)}, cell errors {bad}/{n} "
          f"({bad/max(1,n):.2%}) worst {worst}; certified-frame errors {cert_wrong}; suspects {len(sus)}")
