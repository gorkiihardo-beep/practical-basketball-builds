"""After the PF scan: fit PF, read the user-build finalist frames in-game, refit C, re-solve the user grid."""
import subprocess, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable
def alive(pid):
    return str(pid) in subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True).stdout
def run(*a):
    print(time.strftime("%H:%M:%S"), "RUN", " ".join(a), flush=True)
    r = subprocess.run([PY, "-u", *a], cwd=ROOT); print(time.strftime("%H:%M:%S"), "EXIT", r.returncode, flush=True)
if __name__ == "__main__":
    pid = int(sys.argv[1])
    while alive(pid):
        time.sleep(20)
    run("tools/model_caps.py", "--pos", "PF")
    run("tools/scan_caps.py", "--pos", "C", "--list", "runs/verify_user.txt", "--out", "runs/scans/C_verify_user.jsonl")
    run("tools/holdout_check.py", "compare", "--pos", "C", "--scan", "runs/scans/C_verify_user.jsonl")
    run("tools/import_caps.py", "runs/scans/C_verify_user.jsonl")
    run("tools/model_caps.py", "--pos", "C")
    run("runs/user_grid.py")
    print("== AFTER_PF DONE", flush=True)
