"""Entry point of the packaged Build Finder (see build.ps1)."""
import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()     # search workers re-launch this exe
    from pbopt.webapp import main
    print("Keep this window open while you use Build Finder. Close it to quit.", flush=True)
    main(open_browser="--no-browser" not in sys.argv)
