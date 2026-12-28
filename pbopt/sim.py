"""Build Creator simulator: an exact replica of Practical Basketball's build rules.

Rules (all verified against the game's own tables, see data/gamedata.json):
  * A frame = position, height, wingspan, weight, body type, anomaly.
  * The frame sets the cap of each of the 22 attributes (measured in game, see caps.py).
  * Every attribute starts at 25 and can rise to its cap.
  * Bar cost: 1 per point up to 89, 3 per point above 89.
  * Budget: floor(ratio * sum(cap - 25)) for the position.  A build can be created
    only when the bar is full ("BUILD MAXED OUT": no single +1 still fits).
  * Linked attributes: raising `from` drags `to` up to (from - gap), capped at to's cap;
    so `from` can never exceed cap[to] + gap.
  * Badges unlock automatically at tier thresholds (any one requirement line suffices).
  * Badge points = floor(sum(tier cost of unlocked badges) * position multiplier).
  * Takeovers unlock when any requirement path is met (some are position-locked).
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field, asdict
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Sequence

DATA_DIR = Path(__file__).parent / "data"


@lru_cache(maxsize=1)
def game() -> dict:
    with open(DATA_DIR / "gamedata.json", encoding="utf-8") as f:
        return json.load(f)


G = game()
ATTRS: list[str] = [a["key"] for a in G["attributes"]]
NAMES: dict[str, str] = {a["key"]: a["name"] for a in G["attributes"]}
CATEGORY: dict[str, str] = {a["key"]: a["category"] for a in G["attributes"]}
IDX: dict[str, int] = {k: i for i, k in enumerate(ATTRS)}
N = len(ATTRS)
POSITIONS = list(G["positions"].keys())
BODY_TYPES = G["body_types"]
TIERS = G["badgeTiers"]                      # Bronze..Amethyst (low -> high)
TIER_COST = G["tierCost"]
TIER_BREAK = G["bar"]["tierBreak"]           # 89
TIER2_W = G["bar"]["tier2Weight"]            # 3
BADGE_FAMILY_CAT = {"Layup": "Finishing", "Cross": "Finishing", "Dunk (Driving)": "Finishing",
                    "Dunk (Standing)": "Finishing", "Shooting": "Shooting",
                    "Playmaking": "Playmaking", "Defense": "Defense"}
LINKS = [(IDX[l["from"]], IDX[l["to"]], l["gap"]) for l in G["linkages"]]

POSITION_NAMES = {"PG": "Point Guard", "SG": "Shooting Guard", "SF": "Small Forward",
                  "PF": "Power Forward", "C": "Center"}


def fmt_height(inches: int) -> str:
    return f"{inches // 12}'{inches % 12}\""


# --------------------------------------------------------------------------- frames
@dataclass(frozen=True, order=True)
class Frame:
    pos: str
    height: int
    wingspan: int
    weight: int
    body: str = "Normal"
    anomaly: str = "None"

    def key(self) -> tuple:
        return (self.pos, self.height, self.wingspan, self.weight, self.body, self.anomaly)

    def label(self) -> str:
        return (f"{self.pos} {fmt_height(self.height)} / WS {fmt_height(self.wingspan)} / "
                f"{self.weight} lbs / {self.body} / {self.anomaly}")

    def to_dict(self) -> dict:
        return asdict(self)


def position_rules(pos: str) -> dict:
    return G["positions"][pos]


def valid_frame(f: Frame) -> bool:
    p = position_rules(f.pos)
    return (p["height"][0] <= f.height <= p["height"][1]
            and p["wingspanOverHeight"][0] <= f.wingspan - f.height <= p["wingspanOverHeight"][1]
            and p["weight"][0] <= f.weight <= p["weight"][1] and (f.weight - p["weight"][0]) % 5 == 0
            and f.body in BODY_TYPES and f.anomaly in p["anomalies"])


def all_frames(pos: str, bodies: Iterable[str] | None = None,
               anomalies: Iterable[str] | None = None) -> list[Frame]:
    p = position_rules(pos)
    bodies = list(bodies) if bodies else BODY_TYPES
    anomalies = list(anomalies) if anomalies else p["anomalies"]
    out = []
    for h in range(p["height"][0], p["height"][1] + 1):
        for wo in range(p["wingspanOverHeight"][0], p["wingspanOverHeight"][1] + 1):
            for w in range(p["weight"][0], p["weight"][1] + 1, 5):
                for b in bodies:
                    for a in anomalies:
                        out.append(Frame(pos, h, h + wo, w, b, a))
    return out


# --------------------------------------------------------------------------- bar
def bar_cost(stats: Sequence[int]) -> int:
    """Bar used by a stat line (game function Is)."""
    return sum((min(s, TIER_BREAK) - 25) + TIER2_W * max(0, s - TIER_BREAK) for s in stats)


def attr_cost(value: int) -> int:
    return (min(value, TIER_BREAK) - 25) + TIER2_W * max(0, value - TIER_BREAK)


def budget(caps: Sequence[int], pos: str) -> float:
    """Bar capacity for a frame (game function qm)."""
    s = sum(c - 25 for c in caps)
    k = G["bar"]["K"][pos]
    if k.get("ratio"):
        return math.floor(k["ratio"] * s + 1e-9)
    return 99 * s / k["value"]


def linkage_fill(stats: Sequence[int], caps: Sequence[int]) -> list[int]:
    """Raise linked attributes (game function ki)."""
    s = list(stats)
    for _ in range(50):
        changed = False
        for f, t, gap in LINKS:
            k = min(caps[t], s[f] - gap)
            if s[t] < k:
                s[t] = k
                changed = True
        if not changed:
            break
    return s


def attr_ceiling(caps: Sequence[int], i: int) -> int:
    """Highest value attribute i can take given links (game function Jd)."""
    v = caps[i]
    for f, t, gap in LINKS:
        if f == i:
            v = min(v, caps[t] + gap)
    return v


def attr_floor(stats: Sequence[int], i: int) -> int:
    """Lowest value attribute i may be lowered to given links (game function eg)."""
    v = 25
    for f, t, gap in LINKS:
        if t == i:
            v = max(v, stats[f] - gap)
    return v


@dataclass
class BarStatus:
    used: int
    capacity: float
    score: float          # 0..99 display scale
    display: int
    maxed: bool
    min_increment: float  # cheapest bar cost of one more point (inf if nothing can rise)


def bar_status(stats: Sequence[int], caps: Sequence[int], pos: str) -> BarStatus:
    """Bar display and BUILD MAXED OUT check (game function Wm)."""
    cap_b = budget(caps, pos)
    scale = 99 / cap_b
    used = bar_cost(stats)
    score = used * scale
    inc = math.inf
    for i in range(N):
        if inc <= 1:
            break
        if stats[i] >= attr_ceiling(caps, i):
            continue
        s2 = list(stats)
        s2[i] += 1
        inc = min(inc, bar_cost(linkage_fill(s2, caps)) - used)
    maxed = score + inc * scale > 99 + 1e-6
    display = 99 if maxed else min(99, max(25, math.floor(score + 1e-6)))
    return BarStatus(used, cap_b, score, display, maxed, inc)


def fits(stats: Sequence[int], caps: Sequence[int], pos: str) -> bool:
    return bar_cost(stats) * 99 / budget(caps, pos) <= 99 + 1e-6


def set_attribute(stats: Sequence[int], caps: Sequence[int], pos: str, i: int, target: int) -> list[int]:
    """Move one slider like the game does (game function tg): clamp to links/caps/bar."""
    s = list(stats)
    target = max(attr_floor(s, i), min(target, attr_ceiling(caps, i)))
    while s[i] > target:
        s[i] -= 1
    cap_b = budget(caps, pos)
    while s[i] < target:
        s2 = list(s)
        s2[i] += 1
        s2 = linkage_fill(s2, caps)
        if bar_cost(s2) * 99 / cap_b > 99 + 1e-6:
            break
        s = s2
    return s


def validate_build(stats: Sequence[int], caps: Sequence[int], pos: str) -> list[str]:
    """Return a list of rule violations (empty = the game would accept this build)."""
    errs = []
    if len(stats) != N:
        return [f"need {N} attributes"]
    for i, v in enumerate(stats):
        if v < 25:
            errs.append(f"{ATTRS[i]} below 25")
        if v > caps[i]:
            errs.append(f"{ATTRS[i]} {v} above cap {caps[i]}")
    for f, t, gap in LINKS:
        if stats[t] < min(caps[t], stats[f] - gap):
            errs.append(f"link {ATTRS[f]}->{ATTRS[t]}: {ATTRS[t]} must be >= {min(caps[t], stats[f]-gap)}")
    if not fits(stats, caps, pos):
        errs.append(f"bar over capacity ({bar_cost(stats)} > {budget(caps, pos)})")
    elif not bar_status(stats, caps, pos).maxed:
        errs.append("bar not maxed (game requires BUILD MAXED OUT)")
    return errs


def fill_bar(stats: Sequence[int], caps: Sequence[int], pos: str,
             priority: Sequence[str] | None = None) -> list[int]:
    """Spend any leftover bar so the build is MAXED (the game refuses a partial bar)."""
    s = linkage_fill(stats, caps)
    order = [IDX[a] for a in priority] if priority else list(range(N))
    order += [i for i in range(N) if i not in order]
    changed = True
    while changed:
        changed = False
        for i in order:
            if s[i] >= attr_ceiling(caps, i):
                continue
            s2 = list(s)
            s2[i] += 1
            s2 = linkage_fill(s2, caps)
            if fits(s2, caps, pos):
                s = s2
                changed = True
                break
    return s


# --------------------------------------------------------------------------- badges
BADGES: dict = G["badges"]
BADGE_NAMES = list(BADGES.keys())


def badge_category(name: str) -> str:
    return BADGE_FAMILY_CAT[BADGES[name]["family"]]


def _meets(stats: Sequence[int], req: dict) -> bool:
    return all(stats[IDX[k]] >= v for k, v in req.items())


def badge_tier(name: str, stats: Sequence[int]) -> str | None:
    """Highest unlocked tier for a badge (game function Ym)."""
    b = BADGES[name]
    if b.get("pointsOnly"):
        return None
    for t in reversed(TIERS):
        reqs = b["tiers"].get(t) or []
        if any(_meets(stats, r) for r in reqs):
            return t
    return None


@dataclass
class BadgeReport:
    unlocked: dict            # name -> tier
    total_cost: int
    by_category: dict
    badge_points: int         # floor(total * multiplier)  (game's cardPoints)


def badges(stats: Sequence[int], pos: str) -> BadgeReport:
    unl = {}
    for n in BADGE_NAMES:
        t = badge_tier(n, stats)
        if t:
            unl[n] = t
    total = sum(TIER_COST[t] for t in unl.values())
    cat = {"Finishing": 0, "Shooting": 0, "Playmaking": 0, "Defense": 0}
    for n in unl:
        cat[badge_category(n)] += 1
    mult = position_rules(pos)["badgeMultiplier"]
    return BadgeReport(unl, total, cat, math.floor(total * mult))  # float floor, as in game (170*.7 -> 118)


def next_tier_gaps(stats: Sequence[int]) -> list[dict]:
    """For each badge, the cheapest attribute gaps to reach its next tier."""
    out = []
    for n in BADGE_NAMES:
        b = BADGES[n]
        if b.get("pointsOnly"):
            continue
        cur = badge_tier(n, stats)
        nxt_i = 0 if cur is None else TIERS.index(cur) + 1
        if nxt_i >= len(TIERS):
            continue
        t = TIERS[nxt_i]
        best = None
        for r in b["tiers"].get(t) or []:
            need = {k: v - stats[IDX[k]] for k, v in r.items() if stats[IDX[k]] < v}
            pts = sum(need.values())
            if best is None or pts < best[0]:
                best = (pts, need)
        if best:
            out.append({"badge": n, "from": cur, "to": t, "points": best[0], "needs": best[1]})
    return sorted(out, key=lambda d: d["points"])


# --------------------------------------------------------------------------- takeovers
TAKEOVERS = G["takeover_rules"]


def takeover_allowed(rule: dict, pos: str) -> bool:
    if rule.get("positions") and pos not in rule["positions"]:
        return False
    if pos in (rule.get("excludes") or []):
        return False
    return True


def takeovers(stats: Sequence[int], pos: str) -> list[str]:
    out = []
    for r in TAKEOVERS:
        if not takeover_allowed(r, pos):
            continue
        if r["always"] or any(_meets(stats, p) for p in r["paths"]):
            out.append(r["name"])
    return sorted(out)


# --------------------------------------------------------------------------- animations
def animations(stats: Sequence[int], height: int) -> list[str]:
    out = []
    for a in G["animations"]:
        req = a.get("req") or {}
        h = req.get("height")
        if h:
            if "under" in h and not height < h["under"]:
                continue
            if "over" in h and not height > h["over"]:
                continue
            if "min" in h and height < h["min"]:
                continue
            if "max" in h and height > h["max"]:
                continue
        groups = req.get("all") or []
        if all(any(_meets(stats, alt) for alt in grp) for grp in groups):
            out.append(a["name"])
    return out


# --------------------------------------------------------------------------- leveling & coins
def stats_at_overall(final: Sequence[int], overall: int) -> list[int]:
    f = G["leveling"].get(str(overall))
    if f is None:
        raise ValueError(f"no leveling factor for overall {overall}")
    return [max(25, math.floor(v * f)) for v in final]


def coin_price(attr: str, level: int) -> float:
    kind = "stamina" if attr in ("STA", "FT") else "shared"
    table = G["coins"]["price"].get(kind, {})
    if str(level) in table:
        return table[str(level)]
    c = G["coins"]["logCubic"]
    x = (G["coins"]["stamina"][0] + G["coins"]["stamina"][1] * level) if kind == "stamina" else level
    acc = 0.0
    for coef in c:
        acc = acc * x + coef
    return math.exp(acc)


def coin_table() -> list[list[int]]:
    """[attribute][planned value] = coins to take that attribute from a new character (60 overall) to 85."""
    return [[round(sum(coin_price(a, lv) for lv in range(stats_at_overall([v], 70)[0] + 1, v + 1))) for v in range(100)]
            for a in ATTRS]


def coins_to_finish(final: Sequence[int]) -> int:
    """Coins from a new character to 85 overall, where every attribute is at its planned value.

    The leveling table calls the starting point "70"; the game shows it as 60 overall.
    """
    start = stats_at_overall(final, 70)
    total = 0.0
    for i, a in enumerate(ATTRS):
        for lv in range(start[i] + 1, final[i] + 1):
            total += coin_price(a, lv)
    return round(total)


# --------------------------------------------------------------------------- full evaluation
@dataclass
class BuildReport:
    frame: Frame
    stats: list[int]
    caps: list[int]
    errors: list[str]
    bar: BarStatus
    badges: BadgeReport
    takeovers: list[str]
    extra: dict = field(default_factory=dict)

    def summary(self) -> dict:
        return {
            "frame": self.frame.to_dict(),
            "label": self.frame.label(),
            "stats": dict(zip(ATTRS, self.stats)),
            "caps": dict(zip(ATTRS, self.caps)),
            "valid": not self.errors,
            "errors": self.errors,
            "bar": {"used": self.bar.used, "capacity": self.bar.capacity, "maxed": self.bar.maxed},
            "badge_points": self.badges.badge_points,
            "badges": self.badges.unlocked,
            "badges_by_category": self.badges.by_category,
            "takeovers": self.takeovers,
            **self.extra,
        }


def evaluate(frame: Frame, stats: Sequence[int], caps: Sequence[int]) -> BuildReport:
    stats = list(stats)
    return BuildReport(frame, stats, list(caps), validate_build(stats, caps, frame.pos),
                       bar_status(stats, caps, frame.pos), badges(stats, frame.pos),
                       takeovers(stats, frame.pos))
