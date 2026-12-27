"""Full pipeline after a cap scan:
import caps -> validate -> trade-off maps -> multi-agent research rounds -> report.

Usage: python tools/run_pipeline.py --pos C --scan runs/scans/C_full.jsonl --rounds 4
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pos", default="C")
    ap.add_argument("--scan", nargs="*", default=[])
    ap.add_argument("--rounds", type=int, default=4)
    ap.add_argument("--meta", default="C_meta")
    ap.add_argument("--priority", default="C_speed_dunk_shoot")
    ap.add_argument("--explorers", type=int, default=3)
    ap.add_argument("--per-explorer", type=int, default=4)
    ap.add_argument("--skip-maps", action="store_true")
    a = ap.parse_args()
    if a.scan:
        subprocess.run([sys.executable, str(ROOT / "tools" / "import_caps.py"), *a.scan], check=True)
    for s in a.scan:
        subprocess.run([sys.executable, str(ROOT / "tools" / "validate_caps.py"), s], check=True)
    from pbopt import caps as capsmod
    capsmod.reload()
    print(json.dumps(capsmod.coverage()[a.pos]))
    if not a.skip_maps and a.pos == "C":
        from pbopt.tradeoff import tradeoff_map
        tradeoff_map("C_meta", tag="C_sp_sd")
        tradeoff_map("C_meta", tag="C_sp_sd_shoot",
                     shooting={"Limitless Shooter": "Gold", "Tunnel Vision": "Gold"})
    from pbopt.research.loop import Researcher
    r = Researcher(pos=a.pos, meta=a.meta, priority=a.priority, explorers=a.explorers,
                   per_explorer=a.per_explorer)
    r.run(rounds=a.rounds)
    from pbopt.report import write_report
    print("report:", write_report(r.tag))


if __name__ == "__main__":
    main()
