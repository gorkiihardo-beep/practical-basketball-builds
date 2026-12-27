"""Build a finished build in the game automatically.

Drives Roblox "[ALPHA] Practical Basketball" from any build-creator screen (Player
Appearance, Choose Your Build, Player Profile or Player Upgrade, with or without the
intro popups) to the TAKEOVER screen, then stops so the player picks the takeover.

  1. clicks CONFIRM on intro popups, NEXT on Appearance, CREATE YOUR OWN on Choose
  2. Player Profile: sets position / height / wingspan / weight / anomaly / body, then
     reads the FINAL caps column and checks it against the caps the build was made for
  3. Player Upgrade: clicks the arrows in a precomputed order (pbopt.clickplan, which
     simulates every click with the game's own slider rules); every click is checked
     on screen (the value box must change), so a missed click stops the run
  4. NEXT to the TAKEOVER screen and stop.

Safety: moving the mouse yourself or pressing ESC stops the run at once.
Layout constants are physical pixels on a 3440x1440 monitor (Roblox maximised), measured
from the player's own screenshots.

  python tools/autobuild.py --frame C,83,84,265,Built,None --stats 25,25,45,95,...   (sim.ATTRS order)
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import screen as S  # noqa: E402
from pbopt import sim, clickplan, caps as capsmod  # noqa: E402

U = ctypes.windll.user32

# ---------------------------------------------------------------- layout (3440x1440)
BACK_BOX = (200, 1252, 290, 1264)         # red BACK button (dims under popups)
NEXT_BOX = (375, 1252, 465, 1264)         # green NEXT button (absent on Choose Your Build)
NEXT_BTN = (421, 1258)
CONFIRM_BTN = (1718, 770)                 # CONFIRM on every intro popup
CREATE_OWN = (2049, 748)                  # CREATE YOUR OWN card
TITLE_BOX = (1200, 73, 2270, 120)
BAR_BOX = (2641, 1302, 3115, 1312)        # upgrade fill bar (white fill on grey)

_COL = {  # upgrade-screen arrow x (left, right) per panel
    "fin": (501, 660), "sho": (1074, 1229), "pla": (1643, 1800), "def": (2215, 2372)}
_ROWS = [369, 475, 582, 688, 795, 901]
ARROWS: dict[str, tuple[int, int, int]] = {}   # key -> (x_left, x_right, y)
for col, keys in (("fin", ["CS", "DL", "DD", "SD"]), ("sho", ["MR", "3P", "MS", "FT"]),
                  ("pla", ["PA", "BH", "PC"]), ("def", ["ID", "PD", "LS", "ST", "BK", "RB"])):
    for k, y in zip(keys, _ROWS):
        ARROWS[k] = (*_COL[col], y)
for k, (xl, xr) in {"STA": (435, 573), "SP": (903, 1039), "AC": (1374, 1501),
                    "VT": (1838, 1974), "STR": (2304, 2440)}.items():
    ARROWS[k] = (xl, xr, 1135)


class Stop(Exception):
    pass


# ---------------------------------------------------------------- safety + input
_last = [None]


def _guard():
    if U.GetAsyncKeyState(0x1B) & 0x8000:
        raise Stop("ESC pressed - stopped")
    pt = ctypes.wintypes.POINT() if hasattr(ctypes, "wintypes") else None
    if pt is None:
        import ctypes.wintypes as w
        pt = w.POINT()
    U.GetCursorPos(ctypes.byref(pt))
    if _last[0] and abs(pt.x - _last[0][0]) + abs(pt.y - _last[0][1]) > 12:
        raise Stop("mouse moved by hand - stopped (your game is left where it was)")


def click(x, y, n=1, delay=0.11):
    _guard()
    S.click(x, y, n, delay)
    _last[0] = (x, y)


def mean(box):
    return S.grab(box).reshape(-1, 3).mean(0)


# ---------------------------------------------------------------- screen detection
def popup() -> bool:
    return mean(BACK_BOX)[0] < 110 and mean(NEXT_BOX)[1] < 110


def title_width() -> int:
    g = S.grab(TITLE_BOX).mean(2)
    cols = np.where((g > 150).any(0))[0]
    return int(cols.max() - cols.min()) if len(cols) else 0


def screen_name() -> str:
    if popup():
        return "popup"
    if mean(NEXT_BOX)[1] < 120:
        return "choose"
    w = title_width()
    if w < 380:
        return "takeover"
    if w < 467:
        return "profile"
    if w < 560:
        return "upgrade"
    return "appearance"


def settle(t=0.9):
    time.sleep(t)


# ---------------------------------------------------------------- upgrade screen
def cell_box(k):
    xl, xr, y = ARROWS[k]
    h = 26 if k in ("STA", "SP", "AC", "VT", "STR") else 18
    return (xl + 16, y - h, xr - 16, y + h)


def bar_fill() -> float:
    g = S.grab(BAR_BOX).mean(2)
    return float((g.max(0) > 200).mean())     # share of the bar's length that is white


def run_upgrade(target, caps, pos, log):
    if bar_fill() > 0.02:
        raise Stop("the Player Upgrade screen already has points in it. Press RESET (or lower every stat "
                   "to 25), then run again")
    s, clicks = clickplan.plan(target, caps, pos)
    if s != list(target):
        raise Stop("could not plan this build with the game's slider rules")
    log(f"upgrade: {len(clicks)} clicks")
    t0 = time.time()
    for n, (i, d) in enumerate(clicks, 1):
        k = sim.ATTRS[i]
        xl, xr, y = ARROWS[k]
        box = cell_box(k)
        before = S.grab(box)
        ok = False
        for attempt in range(3):
            click(xr if d > 0 else xl, y, 1, 0.05)
            for _ in range(12):
                if np.abs(S.grab(box) - before).max() > 60:
                    ok = True
                    break
                time.sleep(0.04)
            if ok:
                break
        if not ok:
            raise Stop(f"the game did not take a click on {sim.NAMES[k]} (click {n} of {len(clicks)}). "
                       "Check the screen; the build is partly done")
        if n % 25 == 0 or n == len(clicks):
            el = time.time() - t0
            log(f"upgrade: {n}/{len(clicks)} clicks · about {el / n * (len(clicks) - n):.0f}s left",
                progress=n / len(clicks))
    settle(0.6)
    return bar_fill()


# ---------------------------------------------------------------- main flow
def autobuild(frame: sim.Frame, target, log=print):
    caps, src = capsmod.get(frame)
    if not caps:
        raise Stop("no caps for this frame")
    size = (U.GetSystemMetrics(0), U.GetSystemMetrics(1))
    if size != (3440, 1440):                  # every click position below is measured for this size
        raise Stop(f"automatic building needs a 3440x1440 main monitor (yours is {size[0]}x{size[1]}). "
                   "Set the build by hand from the stats shown; everything else works on any screen")
    if not S.focus_roblox():
        raise Stop("Roblox window not found. Open the game first")
    _last[0] = None
    settle(0.5)
    for _ in range(14):                       # walk to the Player Profile screen
        sc = screen_name()
        log(f"screen: {sc}")
        if sc == "popup":
            click(*CONFIRM_BTN); settle(1.0)
        elif sc == "appearance":
            click(*NEXT_BTN); settle(1.2)
        elif sc == "choose":
            click(*CREATE_OWN); settle(1.5)
        elif sc in ("upgrade", "takeover"):
            click(*BACK_BTN); settle(1.2)
        elif sc == "profile":
            break
    else:
        raise Stop("could not reach the Player Profile screen")

    # ---- Player Profile
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from scan_caps import Scanner
    sc_ = Scanner(log=lambda m: log("profile: " + m))
    import screen as _s
    orig = _s.click
    _s.click = lambda x, y, n=1, delay=0.11: (_guard(), orig(x, y, n, delay), _last.__setitem__(0, (x, y)))
    try:
        log(f"profile: setting {frame.label()}")
        sc_.goto_position(frame.pos)
        pr = sim.position_rules(frame.pos)
        if not sc_.set_cycle("body", frame.body) or not sc_.set_cycle("anom", frame.anomaly):
            raise Stop("could not set body type / anomaly")
        hmin = pr["height"][0]
        sc_.set_numeric("h", frame.height - hmin, pr["height"][1] - hmin + 2)
        sc_.set_numeric("ws", frame.wingspan - frame.height, 7)
        sc_.set_numeric("w", (frame.weight - pr["weight"][0]) // 5, (pr["weight"][1] - pr["weight"][0]) // 5 + 2)
        settle(0.4)
        real = S.read_caps_stable(sc_.reader)
    finally:
        _s.click = orig
    if real is None:
        raise Stop("could not read the caps on the Player Profile screen")
    diff = [(sim.ATTRS[i], c, r) for i, (c, r) in enumerate(zip(caps, real)) if c != r]
    if diff:
        log("profile: in-game caps differ from " + src + " caps: " + ", ".join(f"{k} {c}->{r}" for k, c, r in diff))
        over = [(k, r) for i, (k, c, r) in enumerate(diff) if target[sim.ATTRS.index(k)] > r]
        if over:
            raise Stop("this frame's real caps are lower than predicted for " +
                       ", ".join(f"{sim.NAMES[k]} (cap {r})" for k, r in over) +
                       ". Re-run Find Builds; the frame is now measured")
        caps = real
    log("profile: frame set, caps confirmed")
    click(*NEXT_BTN); settle(1.3)

    # ---- Player Upgrade
    for _ in range(4):
        sc = screen_name()
        if sc == "popup":
            click(*CONFIRM_BTN); settle(1.0)
        elif sc == "upgrade":
            break
        else:
            settle(0.6)
    if screen_name() != "upgrade":
        raise Stop("did not reach the Player Upgrade screen")
    fill = run_upgrade(target, caps, frame.pos, log)
    expect = sim.bar_status(target, caps, frame.pos)
    log(f"upgrade: done; bar fill {fill:.0%} (expected {'MAXED' if expect.maxed else expect.display})")

    # ---- Takeover: stop there
    click(*NEXT_BTN); settle(1.3)
    log("takeover: reached the TAKEOVER screen. Pick your takeover yourself: " + ", ".join(sim.takeovers(target, frame.pos)))
    return {"caps_checked": real, "caps_diff": diff, "bar_fill": fill}


BACK_BTN = (246, 1258)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frame", required=True, help="POS,height_in,wingspan_in,weight,Body,Anomaly")
    ap.add_argument("--stats", required=True, help="22 values in sim.ATTRS order")
    a = ap.parse_args()
    p, h, ws, w, b, an = a.frame.split(",")
    fr = sim.Frame(p, int(h), int(ws), int(w), b, an)
    st = [int(x) for x in a.stats.split(",")]
    try:
        autobuild(fr, st, log=lambda m, progress=None: print(m, flush=True))
    except Stop as e:
        print("STOPPED:", e)


if __name__ == "__main__":
    main()
