"""Detached post-scan chain (resumable by re-running; each step is idempotent-ish).

1. wait for the SG/PG scan process to exit
2. read the C verify frames exactly, import, refit models
3. C: one more research round on verified caps + report
4. SG, PG research (3 rounds each, waits for SF research to finish first to share CPU)
5. verify top SF/SG/PG frames in-game, import, refit, one final round each + reports
"""
import subprocess, sys, time
from pathlib import Path
import os
ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable


def alive(pid):
    out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True).stdout
    return str(pid) in out


def wait(pid):
    while alive(pid):
        time.sleep(20)


def run(*args):
    print(time.strftime("%H:%M:%S"), "RUN", " ".join(args), flush=True)
    r = subprocess.run([PY, "-u", *args], cwd=ROOT)
    print(time.strftime("%H:%M:%S"), "EXIT", r.returncode, flush=True)
    return r.returncode


def pipeline(pos, rounds, *extra):
    return run("tools/run_pipeline.py", "--pos", pos, "--meta", f"{pos}_meta",
               "--priority", "C_speed_dunk_shoot" if pos == "C" else f"{pos}_meta",
               "--skip-maps", "--rounds", str(rounds), *extra)


def verify(pos, since):
    lst = f"runs/verify_{pos}.txt"
    run("tools/verify_frames.py", "--pos", pos, "--top", "5", "--since", str(since), "--out", lst)
    if Path(ROOT / lst).read_text().strip():
        scan = f"runs/scans/{pos}_verify.jsonl"
        run("tools/scan_caps.py", "--pos", pos, "--list", lst, "--out", scan)
        run("tools/holdout_check.py", "compare", "--pos", pos, "--scan", scan)
        run("tools/import_caps.py", scan)
        run("tools/model_caps.py", "--pos", pos)


if __name__ == "__main__":
    scan_pid, sf_pid = int(sys.argv[1]), int(sys.argv[2])
    t0 = float((ROOT / "runs" / "pipeline_start.txt").read_text())
    wait(scan_pid)
    for pos in ("SG", "PG"):
        run("tools/model_caps.py", "--pos", pos)
    verify("C", t0)
    pipeline("C", 1)
    wait(sf_pid)
    t1 = time.time()
    pipeline("SG", 3)
    pipeline("PG", 3)
    for pos in ("SF", "SG", "PG"):
        verify(pos, t1 if pos != "SF" else t0)
        pipeline(pos, 1)
    print("== FINALIZE DONE", flush=True)
