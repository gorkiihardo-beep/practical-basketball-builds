"""Meta scoring model: what makes a build strong, not just big numbers.

A Profile says how much each badge, takeover and raw attribute is worth for a
role.  It is plain JSON so the research agents (Opus especially) can revise it
between rounds; every revision is versioned in the research store.

Score of a build =
    badge_w   * sum_b value[b] * tier_cost(tier_b)        (badge quality, meta-weighted)
  + points_w  * badge_points                              (raw badge points to equip)
  + attr_w    * sum_a weight[a] * curve(stat_a)           (raw attribute utility, concave)
  + takeover_w* max value of an unlocked takeover
Curve marginals fall as an attribute climbs (25-60 full value ... 95-99 low value),
so the model prefers balanced strength over one huge number.
"""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

from . import sim

# marginal value per point of an attribute inside each band (concave curve)
CURVE_BANDS = [(25, 60, 0.20), (60, 70, 0.85), (70, 80, 1.00), (80, 89, 0.85), (89, 95, 0.60), (95, 99, 0.40)]

PROFILE_DIR = Path(__file__).parent / "data" / "profiles"


def curve_value(v: int) -> float:
    tot = 0.0
    for lo, hi, m in CURVE_BANDS:
        if v > lo:
            tot += (min(v, hi) - lo) * m
    return tot


CURVE_MAX = curve_value(99)


@dataclass
class Profile:
    name: str
    pos: str
    description: str = ""
    badge_w: float = 1.0
    points_w: float = 0.25
    attr_w: float = 1.0
    takeover_w: float = 1.0
    badge_value: dict = field(default_factory=dict)      # badge -> 0..1.5
    attr_weight: dict = field(default_factory=dict)      # attr key -> 0..3
    takeover_value: dict = field(default_factory=dict)   # takeover -> points
    min_stats: dict = field(default_factory=dict)        # hard floors (directives)
    min_badges: dict = field(default_factory=dict)       # badge -> min tier
    require_takeover: str | None = None
    frame_filter: dict = field(default_factory=dict)     # e.g. {"anomaly": ["Agility"], "height": [84, 87]}
    tier_values: dict = field(default_factory=dict)      # optional objective value per tier (default: tier cost)
    version: int = 1

    # ---------------------------------------------------------------- io
    def to_dict(self) -> dict:
        return copy.deepcopy(self.__dict__)

    @classmethod
    def from_dict(cls, d: dict) -> "Profile":
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        return cls(**known)

    @classmethod
    def load(cls, name_or_path: str) -> "Profile":
        p = Path(name_or_path)
        if not p.exists():
            p = PROFILE_DIR / f"{name_or_path}.json"
        with open(p, encoding="utf-8") as f:
            return cls.from_dict(json.load(f))

    def save(self, path: str | Path | None = None) -> Path:
        path = Path(path) if path else PROFILE_DIR / f"{self.name}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=1)
        return path

    def derive(self, name: str, **changes) -> "Profile":
        d = self.to_dict()
        for k, v in changes.items():
            if isinstance(v, dict) and isinstance(d.get(k), dict):
                d[k] = {**d[k], **v}
            else:
                d[k] = v
        d["name"] = name
        d["version"] = 1
        return Profile.from_dict(d)

    # ---------------------------------------------------------------- frame filter
    def frame_ok(self, f: sim.Frame) -> bool:
        ff = self.frame_filter or {}
        for key in ("body", "anomaly"):
            if ff.get(key) and getattr(f, key) not in ff[key]:
                return False
        for key in ("height", "weight", "wingspan"):
            rng = ff.get(key)
            if rng and not (rng[0] <= getattr(f, key) <= rng[1]):
                return False
        if ff.get("wingspan_over"):
            lo, hi = ff["wingspan_over"]
            if not lo <= f.wingspan - f.height <= hi:
                return False
        return True


@dataclass
class Score:
    total: float
    badge: float
    points: float
    attrs: float
    takeover: float
    best_takeover: str | None
    meets_requirements: bool

    def to_dict(self) -> dict:
        return dict(self.__dict__)


def score(stats: Sequence[int], pos: str, prof: Profile) -> Score:
    rep = sim.badges(stats, pos)
    b = sum(prof.badge_value.get(n, 0.0) * sim.TIER_COST[t] for n, t in rep.unlocked.items())
    a = sum(prof.attr_weight.get(k, 0.0) * curve_value(stats[i]) for i, k in enumerate(sim.ATTRS))
    tos = sim.takeovers(stats, pos)
    best_to, tv = None, 0.0
    for t in tos:
        v = prof.takeover_value.get(t, 0.0)
        if v > tv or best_to is None:
            best_to, tv = t, max(tv, v)
    ok = all(stats[sim.IDX[k]] >= v for k, v in prof.min_stats.items())
    for n, t in prof.min_badges.items():
        got = rep.unlocked.get(n)
        ok &= got is not None and sim.TIERS.index(got) >= sim.TIERS.index(t)
    if prof.require_takeover:
        ok &= prof.require_takeover in tos
    total = prof.badge_w * b + prof.points_w * rep.badge_points + prof.attr_w * a + prof.takeover_w * tv
    return Score(round(total, 3), round(prof.badge_w * b, 3), round(prof.points_w * rep.badge_points, 3),
                 round(prof.attr_w * a, 3), round(prof.takeover_w * tv, 3), best_to, ok)
