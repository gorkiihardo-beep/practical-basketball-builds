"""Sequential design scans for further positions (detached-friendly)."""
import subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
for pos in sys.argv[1:] or ["SF", "SG", "PG"]:
    out = ROOT / "runs" / "scans" / f"{pos}_design.jsonl"
    subprocess.run([sys.executable, "-u", str(ROOT / "tools" / "scan_caps.py"), "--pos", pos,
                    "--out", str(out), "--design"], check=False)
    subprocess.run([sys.executable, str(ROOT / "tools" / "import_caps.py"), str(out)], check=False)
    print(f"== {pos} scan finished", flush=True)
