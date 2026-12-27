"""Side process: grab the caps column repeatedly, keep glyphs the reader rejects (for labeling)."""
import sys, time, numpy as np
import screen as S
r = S.DigitReader()
seen = []
end = time.time() + float(sys.argv[1] if len(sys.argv) > 1 else 1800)
while time.time() < end:
    img = S.grab(S.CAPS_BOX)
    for y0, y1 in [b for b in S.bands(S.text_mask(img)) if 9 <= b[1] - b[0] <= 16]:
        for g in S.glyphs_of_row(img[y0:y1]):
            if r.digit(g)[0] is None and all(((g - s) ** 2).sum() > 0.3 for s in seen):
                seen.append(g)
    np.save("unknown_glyphs.npy", np.array(seen) if seen else np.zeros((0, S.GH, S.GW)))
    time.sleep(0.15)
