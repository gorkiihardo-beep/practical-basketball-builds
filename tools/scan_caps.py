"""Read every frame's attribute caps straight from the game.

Prerequisite: Roblox open on Practical Basketball, 'Create your own' -> PLAYER PROFILE
screen visible, window maximised on a 3440x1440 primary monitor (see screen.py).

Usage:
  python tools/scan_caps.py --pos C --out scans/C_full.jsonl            # whole position
  python tools/scan_caps.py --pos C --bodies Normal --anomalies None    # a slice
Resumable: frames already in --out are skipped.  Each read is pixel-exact (template
digits) and must be identical on two consecutive grabs.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import screen as S  # noqa: E402
from pbopt import sim  # noqa: E402

POS_ORDER = ["PG", "SG", "SF", "PF", "C"]


class Scanner:
    def __init__(self, log=print):
        self.reader = S.DigitReader()
        self.log = log
        self.refs = {}

    # -------- profile rows
    def sig(self, row):
        time.sleep(0.15)
        return S.label_signature(S.ROW_Y[row])

    def goto_position(self, pos):
        """Cycle positions, identify Center as the narrowest label, then step to pos."""
        widths = []
        for _ in range(5):
            widths.append(self.sig("pos").shape[1])
            S.click(S.ARROW_R, S.ROW_Y["pos"], 1, 0.35)
        c_idx = int(np.argmin(widths))           # index (in this cycle) where CENTER was shown
        cur = (POS_ORDER.index("C") - c_idx) % 5  # position index shown at cycle start (= now)
        steps = (POS_ORDER.index(pos) - cur) % 5
        if steps == 0:                            # re-enter to reset defaults
            steps = 5
        S.click(S.ARROW_R, S.ROW_Y["pos"], steps, 0.35)
        time.sleep(0.5)
        self.pos = pos
        # name the cycling labels by anchoring on the narrowest one (SLIM body, NONE anomaly)
        self.refs = {"body": {}, "anom": {}}
        for row, names, anchor in (("body", sim.BODY_TYPES, "Slim"),
                                   ("anom", sim.position_rules(pos)["anomalies"], "None")):
            sigs = []
            for _ in names:
                sigs.append(self.sig(row))
                S.click(S.ARROW_R, S.ROW_Y[row], 1, 0.3)
            k = int(np.argmin([s.shape[1] for s in sigs]))
            a0 = names.index(anchor)
            for j, s in enumerate(sigs):
                self.refs[row][names[(a0 + j - k) % len(names)]] = s
        self.log(f"at position {pos}; label refs captured")

    def set_cycle(self, row, want):
        names = sim.BODY_TYPES if row == "body" else sim.position_rules(self.pos)["anomalies"]
        for _ in range(len(names) + 2):
            s = self.sig(row)
            if S.same_label(s, self.refs[row][want]):
                return True
            S.click(S.ARROW_R, S.ROW_Y[row], 1, 0.3)
        return False

    def set_numeric(self, row, k, clamp):
        S.click(S.ARROW_L, S.ROW_Y[row], clamp, 0.07)
        if k > 0:
            S.click(S.ARROW_R, S.ROW_Y[row], k, 0.09)

    # -------- scanning
    def scan(self, out: Path, bodies, anomalies, heights=None, wos=None, weights=None):
        pr = sim.position_rules(self.pos)
        hmin, hmax = pr["height"]
        wmin, wmax = pr["weight"]
        heights = heights or list(range(hmin, hmax + 1))
        wos = wos if wos is not None else list(range(pr["wingspanOverHeight"][0], pr["wingspanOverHeight"][1] + 1))
        weights = weights or list(range(wmin, wmax + 1, 5))
        done = set()
        if out.exists():
            for ln in open(out, encoding="utf-8"):
                d = json.loads(ln)
                if d.get("caps"):
                    done.add((d["height"], d["wingspan"], d["weight"], d["body"], d["anomaly"]))
        nh = (hmax - hmin) + 2
        nw = (wmax - wmin) // 5 + 2
        t0, n = time.time(), 0
        with open(out, "a", encoding="utf-8") as fo:
            for b in bodies:
                for a in anomalies:
                    todo = [(h, h + wo, w) for h in heights for wo in wos for w in weights
                            if (h, h + wo, w, b, a) not in done]
                    if not todo:
                        continue
                    if not self.set_cycle("body", b) or not self.set_cycle("anom", a):
                        self.log(f"could not set {b}/{a}")
                        continue
                    for h in heights:
                        for wo in wos:
                            ws_ = [w for w in weights if (h, h + wo, w, b, a) not in done]
                            if not ws_:
                                continue
                            self.set_numeric("h", h - hmin, nh)
                            self.set_numeric("ws", wo, 7)
                            cur = None
                            for w in ws_:
                                if cur is None:
                                    self.set_numeric("w", (w - wmin) // 5, nw)
                                else:
                                    S.click(S.ARROW_R, S.ROW_Y["w"], (w - cur) // 5, 0.09)
                                cur = w
                                time.sleep(0.22)
                                caps = S.read_caps_stable(self.reader)
                                rec = {"pos": self.pos, "height": h, "wingspan": h + wo, "weight": w,
                                       "body": b, "anomaly": a, "caps": caps}
                                fo.write(json.dumps(rec) + "\n")
                                fo.flush()
                                n += 1
                    self.log(f"{self.pos} {b}/{a} done; {n} frames in {time.time()-t0:.0f}s")
        return n


def design_frames(pos, lines=None, sweep_weights=None):
    """Sparse design that pins the linear cap model (see pbopt/capmodel.py):
    full weight sweeps on the 4 (height, wingspan) corner lines + a wingspan sweep at every
    height for the lightest and heaviest weight.  All 8 grid corners are included."""
    pr = sim.position_rules(pos)
    h0, h1 = pr["height"]
    o0, o1 = pr["wingspanOverHeight"]
    w0, w1 = pr["weight"]
    lines = lines or [(h0, o0), (h0, o1), (h1, o0), (h1, o1)]
    sweep_weights = sweep_weights or [w0, w1]
    return lines, sweep_weights


def scan_design(sc: Scanner, out: Path, bodies, anomalies, log=print):
    pr = sim.position_rules(sc.pos)
    hmin, hmax = pr["height"]
    wmin, wmax = pr["weight"]
    o0, o1 = pr["wingspanOverHeight"]
    nh = hmax - hmin + 2
    nw = (wmax - wmin) // 5 + 2
    lines, sweeps = design_frames(sc.pos)
    done = set()
    if out.exists():
        for ln in open(out, encoding="utf-8"):
            d = json.loads(ln)
            if d.get("caps"):
                done.add((d["height"], d["wingspan"], d["weight"], d["body"], d["anomaly"]))
    t0, n = time.time(), 0

    nulls = 0

    def read(fo, h, ws, w, b, a):
        nonlocal n, nulls
        time.sleep(0.22)
        caps = S.read_caps_stable(sc.reader)
        nulls = 0 if caps else nulls + 1
        if nulls >= 5:
            raise SystemExit("5 unreadable frames in a row - not on the PLAYER PROFILE screen? stopping")
        fo.write(json.dumps({"pos": sc.pos, "height": h, "wingspan": ws, "weight": w, "body": b,
                             "anomaly": a, "caps": caps}) + "\n")
        fo.flush()
        done.add((h, ws, w, b, a))
        n += 1

    with open(out, "a", encoding="utf-8") as fo:
        for b in bodies:
            for a in anomalies:
                if not sc.set_cycle("body", b) or not sc.set_cycle("anom", a):
                    log(f"could not set {b}/{a}")
                    continue
                # 1) wingspan sweeps at fixed weights
                for w in sweeps:
                    if all((h, h + o, w, b, a) in done for h in range(hmin, hmax + 1) for o in range(o0, o1 + 1)):
                        continue
                    sc.set_numeric("w", (w - wmin) // 5, nw)
                    for h in range(hmin, hmax + 1):
                        todo = [o for o in range(o0, o1 + 1) if (h, h + o, w, b, a) not in done]
                        if not todo:
                            continue
                        sc.set_numeric("h", h - hmin, nh)
                        sc.set_numeric("ws", 0, 7)
                        cur = 0
                        for o in todo:
                            if o != cur:
                                S.click(S.ARROW_R, S.ROW_Y["ws"], o - cur, 0.09)
                                cur = o
                            read(fo, h, h + o, w, b, a)
                # 2) full weight sweeps on the corner lines
                for h, o in lines:
                    ws_ = [w for w in range(wmin, wmax + 1, 5) if (h, h + o, w, b, a) not in done]
                    if not ws_:
                        continue
                    sc.set_numeric("h", h - hmin, nh)
                    sc.set_numeric("ws", o, 7)
                    cur = None
                    for w in ws_:
                        if cur is None:
                            sc.set_numeric("w", (w - wmin) // 5, nw)
                        else:
                            S.click(S.ARROW_R, S.ROW_Y["w"], (w - cur) // 5, 0.09)
                        cur = w
                        read(fo, h, h + o, w, b, a)
                log(f"{sc.pos} {b}/{a} design done; {n} frames in {time.time()-t0:.0f}s")
    return n


def scan_list(sc: Scanner, out: Path, items):
    pr = sim.position_rules(sc.pos)
    hmin, wmin = pr["height"][0], pr["weight"][0]
    nh = pr["height"][1] - hmin + 2
    nw = (pr["weight"][1] - wmin) // 5 + 2
    with open(out, "a", encoding="utf-8") as fo:
        for h, ws, w, b, a in items:
            if not sc.set_cycle("body", b) or not sc.set_cycle("anom", a):
                continue
            sc.set_numeric("h", h - hmin, nh)
            sc.set_numeric("ws", ws - h, 7)
            sc.set_numeric("w", (w - wmin) // 5, nw)
            time.sleep(0.35)
            caps = S.read_caps_stable(sc.reader)
            fo.write(json.dumps({"pos": sc.pos, "height": h, "wingspan": ws, "weight": w, "body": b,
                                 "anomaly": a, "caps": caps}) + "\n")
            fo.flush()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pos", default="C")
    ap.add_argument("--out", required=True)
    ap.add_argument("--bodies", default=",".join(sim.BODY_TYPES))
    ap.add_argument("--anomalies", default="")
    ap.add_argument("--list", help="file of 'pos,h,ws,w,body,anomaly' lines to (re)scan individually")
    ap.add_argument("--design", action="store_true",
                    help="sparse design (corner weight lines + wingspan sweeps) instead of every frame")
    a = ap.parse_args()
    anoms = a.anomalies.split(",") if a.anomalies else sim.position_rules(a.pos)["anomalies"]
    sc = Scanner(log=lambda m: print(time.strftime("%H:%M:%S"), m, flush=True))
    if not S.focus_roblox():
        sys.exit("Roblox window not found")
    if not S.read_caps_stable(sc.reader):
        sys.exit("cannot read caps - open the PLAYER PROFILE screen first")
    sc.goto_position(a.pos)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if a.list:
        items = []
        for ln in open(a.list):
            p = ln.strip().split(",")
            if len(p) == 6 and p[0] == a.pos:
                items.append((int(p[1]), int(p[2]), int(p[3]), p[4], p[5]))
        scan_list(sc, out, items)
    elif a.design:
        scan_design(sc, out, a.bodies.split(","), anoms, log=sc.log)
    else:
        sc.scan(out, a.bodies.split(","), anoms)


if __name__ == "__main__":
    main()
