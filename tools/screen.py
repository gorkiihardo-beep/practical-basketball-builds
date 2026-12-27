"""Screen + input helpers for reading the in-game Build Creator (Windows, Roblox window maximised).

Coordinates are physical pixels for a 3440x1440 primary monitor (the layout scales with
resolution; set the constants below for another monitor).  Reading is pixel-exact:
the caps column is binarised and each digit glyph is matched against templates of the
game's own font (tools/glyphs.npz), so a digit is either recognised exactly or rejected.
"""
from __future__ import annotations

import ctypes
import time
from pathlib import Path

import numpy as np
from PIL import ImageGrab

ctypes.windll.user32.SetProcessDPIAware()
U = ctypes.windll.user32

# ---- layout (3440x1440)
CAPS_BOX = (3240, 110, 3303, 1240)       # caps ("FINAL") column of the Player Profile screen
ROW_Y = {"pos": 193, "h": 350, "ws": 508, "w": 668, "anom": 825, "body": 983}
ARROW_L, ARROW_R = 1220, 1333
LABEL_BOX = lambda y: (180, y - 38, 900, y + 38)   # noqa: E731  value text of a profile row
GLYPHS = Path(__file__).with_name("glyphs.npz")
GW, GH = 10, 13


def focus_roblox() -> bool:
    import subprocess
    hwnd = None
    EnumWindows = U.EnumWindows
    buf = ctypes.create_unicode_buffer(256)
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def cb(h, _):
        U.GetWindowTextW(h, buf, 256)
        if buf.value == "Roblox" and U.IsWindowVisible(h):
            found.append(h)
        return True
    EnumWindows(cb, 0)
    if not found:
        return False
    hwnd = found[0]
    if U.GetForegroundWindow() != hwnd:
        U.keybd_event(0x12, 0, 0, 0)
        U.keybd_event(0x12, 0, 2, 0)
        U.ShowWindow(hwnd, 3)
        U.SetForegroundWindow(hwnd)
        time.sleep(0.3)
    return True


def click(x: int, y: int, n: int = 1, delay: float = 0.11):
    focus_roblox()
    U.SetCursorPos(x - 5, y - 3)
    U.mouse_event(1, 2, 1, 0, 0)
    time.sleep(0.04)
    for _ in range(n):
        U.SetCursorPos(x, y)
        U.mouse_event(1, 1, 0, 0, 0)
        U.mouse_event(1, -1, 0, 0, 0)
        time.sleep(0.025)
        U.mouse_event(2, 0, 0, 0, 0)
        time.sleep(0.035)
        U.mouse_event(4, 0, 0, 0, 0)
        time.sleep(delay)


def grab(box) -> np.ndarray:
    return np.asarray(ImageGrab.grab(bbox=box, all_screens=True).convert("RGB")).astype(np.int16)


def text_mask(img: np.ndarray, th: int = 150) -> np.ndarray:
    mx = img.max(-1)
    mn = img.min(-1)
    return (mx > th) & ((mx - mn) < 40)          # bright and grey (deltas are red/green)


def bands(mask: np.ndarray, axis: int = 1):
    on = mask.any(axis)
    out, s = [], None
    for i, v in enumerate(on):
        if v and s is None:
            s = i
        elif not v and s is not None:
            out.append((s, i))
            s = None
    if s is not None:
        out.append((s, len(on)))
    return out


def _norm(gray, m, x0, x1):
    g = gray[:, x0:x1]
    ys = np.where(m[:, x0:x1].any(1))[0]
    if len(ys) == 0:
        return np.zeros((GH, GW), np.float32)
    g = g[ys.min():ys.max() + 1]
    canvas = np.zeros((GH, GW), np.float32)
    h, w = min(GH, g.shape[0]), min(GW, g.shape[1])
    canvas[:h, :w] = g[:h, :w] / 255.0
    return canvas


def glyphs_of_row(img_row: np.ndarray, reader=None):
    """Split a text row into glyph images (grey levels), left to right.
    Touching digits (e.g. "77") are split at the cut that best matches two templates."""
    m = text_mask(img_row)
    gray = img_row.max(-1).astype(np.float32)
    out = []
    for x0, x1 in bands(m, axis=0):
        if x1 - x0 > 14:
            cuts = range(x0 + 4, x1 - 3)
            if reader is not None:
                cut = min(cuts, key=lambda c: reader.digit(_norm(gray, m, x0, c))[1] + reader.digit(_norm(gray, m, c, x1))[1])
            else:
                cut = min(cuts, key=lambda x: (m[:, x].sum(), abs(x - (x0 + x1) / 2)))
            out += [_norm(gray, m, x0, cut), _norm(gray, m, cut, x1)]
        else:
            out.append(_norm(gray, m, x0, x1))
    return out


class DigitReader:
    def __init__(self, path=GLYPHS):
        d = np.load(path)
        self.T = d["templates"]
        self.L = [str(x) for x in d["labels"]]

    def digit(self, g: np.ndarray) -> tuple[str | None, float]:
        dist = ((self.T - g[None]) ** 2).sum((1, 2))
        i = int(dist.argmin())
        s = sorted(dist)
        # reject unless clearly closest to one label
        second = min((dist[j] for j in range(len(dist)) if self.L[j] != self.L[i]), default=1e9)
        if dist[i] > 2.5 or second < dist[i] * 1.8:
            return None, float(dist[i])
        return self.L[i], float(dist[i])

    def read_caps(self) -> list[int] | None:
        img = grab(CAPS_BOX)
        rows = [b for b in bands(text_mask(img)) if 9 <= b[1] - b[0] <= 16]
        if len(rows) != 22:
            return None
        vals = []
        for y0, y1 in rows:
            gl = glyphs_of_row(img[y0:y1], self)
            if len(gl) != 2:
                return None
            ds = [self.digit(g)[0] for g in gl]
            if None in ds:
                return None
            vals.append(int("".join(ds)))
        return vals


def read_caps_stable(reader: DigitReader, tries: int = 8) -> list[int] | None:
    last = None
    for _ in range(tries):
        v = reader.read_caps()
        if v is not None and v == last and all(25 <= x <= 99 for x in v):
            return v
        last = v
        time.sleep(0.08)
    return None


def label_signature(y: int) -> np.ndarray:
    """Binary image of a profile row's value text (for matching body/anomaly/position names)."""
    img = grab(LABEL_BOX(y))
    m = text_mask(img, 180)
    xs = np.where(m.any(0))[0]
    if len(xs) == 0:
        return np.zeros((1, 1), bool)
    return m[:, xs.min():xs.max() + 1]


def same_label(a: np.ndarray, b: np.ndarray) -> bool:
    if abs(a.shape[1] - b.shape[1]) > 3 or a.shape[0] != b.shape[0]:
        return False
    w = min(a.shape[1], b.shape[1])
    return (a[:, :w] != b[:, :w]).mean() < 0.06
