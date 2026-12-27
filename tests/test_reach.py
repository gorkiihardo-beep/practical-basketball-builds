"""The Finder page's live limits (assets/reach.js) must agree with the exact solver."""
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
from scipy.optimize import Bounds, LinearConstraint, milp

from pbopt import sim, webapp

JS = Path(webapp.WEB) / "assets" / "reach.js"
CASES = [("PG", {"DD": 99}, {}), ("PG", {"DD": 99, "SP": 95}, {}), ("PG", {"3P": 96, "PD": 85}, {"Space Maker": "Amethyst"}),
         ("C", {"SD": 93, "SP": 80}, {"Rim Saver": "Gold", "Tunnel Vision": "Silver"}),
         ("SF", {"3P": 90, "BK": 80, "RB": 85}, {"Traffic Finisher": "Silver"})]


def exact_max(pos, rows, mins, badges, k):
    """Highest value of stat k over the frames, by integer programming on the rules in sim.py."""
    n = sim.N
    alts = [[]]
    for b, t in badges.items():
        alts = [a + [r] for a in alts for r in sim.BADGES[b]["tiers"][t]]
    best = 0
    for alt in alts:
        lo = np.full(n, 25.0)
        for req in [mins, *alt]:
            for a, v in req.items():
                lo[sim.IDX[a]] = max(lo[sim.IDX[a]], v)
        for r in rows:
            caps = r[6:]
            if any(lo > caps) or (best and caps[k] <= best):
                continue
            # variables: stat i, and its points above the tier break
            A, up = [], []
            for f, t, gap in sim.LINKS:
                row = np.zeros(2 * n); row[f], row[t] = 1, -1
                A.append(row); up.append(gap)
            for i in range(n):
                row = np.zeros(2 * n); row[i], row[n + i] = 1, -1
                A.append(row); up.append(sim.TIER_BREAK)
            A.append(np.r_[np.ones(n), np.full(n, sim.TIER2_W - 1.0)]); up.append(sim.budget(caps, pos) + 25 * n)
            c = np.zeros(2 * n); c[k] = -1
            res = milp(c, constraints=LinearConstraint(np.array(A), -np.inf, up), integrality=np.ones(2 * n),
                       bounds=Bounds(np.r_[lo, np.zeros(n)], np.r_[np.array(caps, float), np.full(n, 99.0)]))
            if res.x is not None:
                best = max(best, round(res.x[k]))
    return best


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_limits_match_solver(tmp_path):
    rng = np.random.default_rng(1)
    cases = []
    for pos, mins, badges in CASES:
        rows = webapp.limits(pos)["rows"]
        able = [r for r in rows if all(r[6 + sim.IDX[a]] >= v for a, v in mins.items())]
        rows = [able[i] for i in rng.choice(len(able), min(12, len(able)), replace=False)]
        cases.append({"pos": pos, "rows": rows, "mins": {sim.IDX[a]: v for a, v in mins.items()},
                      "groups": [[{sim.IDX[a]: v for a, v in r.items()} for r in sim.BADGES[b]["tiers"][t]] for b, t in badges.items()]})
    f = tmp_path / "in.json"
    f.write_text(json.dumps({"rules": webapp.game_data()["rules"], "cases": cases}))
    js = ("const {makeReach}=require(process.argv[1]),d=JSON.parse(require('fs').readFileSync(process.argv[2]));"
          "console.log(JSON.stringify(d.cases.map(c=>{c.rows.forEach(r=>r.p=c.pos);const R=makeReach(c.rows,d.rules);"
          "return Array.from({length:22},(_,k)=>{const m={...c.mins};delete m[k];return R.max(k,R.ways(m,c.groups));});})))")
    got = json.loads(subprocess.run(["node", "-e", js, str(JS), str(f)], capture_output=True, text=True, check=True).stdout)
    for (pos, mins, badges), case, res in zip(CASES, cases, got):
        for k in range(sim.N):
            others = {a: v for a, v in mins.items() if sim.IDX[a] != k}
            assert res[k] == exact_max(pos, case["rows"], others, badges, k), (pos, mins, badges, sim.ATTRS[k])


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_badge_pick_sets_stat_floor(tmp_path):
    rows = webapp.limits("C")["rows"]
    tier = lambda b, t: [{sim.IDX[a]: v for a, v in r.items()} for r in sim.BADGES[b]["tiers"][t]]
    f = tmp_path / "in.json"
    f.write_text(json.dumps({"rules": webapp.game_data()["rules"], "rows": rows,
                             "one": [tier("Deep Post Bag", "Diamond")], "either": [tier("Traffic Finisher", "Silver")]}))
    js = ("const {makeReach}=require(process.argv[1]),d=JSON.parse(require('fs').readFileSync(process.argv[2]));d.rows.forEach(r=>r.p='C');"
          "const R=makeReach(d.rows,d.rules);console.log(JSON.stringify([d.one,d.either].map(g=>R.floor(R.keep(R.ways({},g))))))")
    one, either = json.loads(subprocess.run(["node", "-e", js, str(JS), str(f)], capture_output=True, text=True, check=True).stdout)
    assert one == sim.linkage_fill([87 if a == "PC" else 25 for a in sim.ATTRS], [99] * sim.N)
    ways = sim.BADGES["Traffic Finisher"]["tiers"]["Silver"]      # several ways: only what they share is certain
    for i, a in enumerate(sim.ATTRS):
        lines = [sim.linkage_fill([w.get(x, 25) for x in sim.ATTRS], [99] * sim.N)[i] for w in ways]
        assert either[i] >= min(lines), a
