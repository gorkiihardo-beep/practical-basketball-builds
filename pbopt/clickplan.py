"""Turn a target build into the exact arrow clicks the game's Player Upgrade screen accepts.

Each click is simulated with sim.set_attribute (the game's own slider rule: caps, linkages,
upgrade bar), so the plan only contains clicks the game will take, in an order where no
linked stat overshoots its target.
"""
from __future__ import annotations

from typing import Sequence

from . import sim


def plan(target: Sequence[int], caps: Sequence[int], pos: str, start: Sequence[int] | None = None):
    """Return (final_stats, clicks); clicks = [(attr_index, +1 or -1), ...]."""
    s = list(start or [25] * sim.N)
    tgt = list(target)
    clicks: list[tuple[int, int]] = []
    order = sorted(range(sim.N), key=lambda i: -tgt[i])      # high targets first
    for _ in range(300):
        prog = False
        for i in order:
            while s[i] != tgt[i]:
                d = 1 if s[i] < tgt[i] else -1
                n = sim.set_attribute(s, caps, pos, i, s[i] + d)
                if n[i] == s[i] or any((n[j] > tgt[j] and n[j] > s[j]) for j in range(sim.N) if j != i):
                    break
                s = n
                clicks.append((i, d))
                prog = True
        if s == tgt or not prog:
            break
    return s, clicks
