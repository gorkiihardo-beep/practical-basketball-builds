"""Default scoring profiles.  Agents refine copies of these; the originals stay as baselines.

Badge values reflect the community meta (badge guides / tier lists, Dec 2026) and
the game's own badge descriptions: contest/shot-quality badges (Tunnel Vision,
Intimidator, Rim Saver, Traffic Finisher) matter most; dribble-flair badges matter
little for bigs.
"""
from __future__ import annotations

from .meta import Profile

# ---- badge meta value by role group (0 = worthless, 1 = core, >1 = must-have)
BIG = {
    "Tunnel Vision": 1.0, "Limitless Shooter": 0.8, "Catch & Pop": 0.9, "Quick Draw": 0.7,
    "Corner Spot-Up": 0.5, "Midrange Maestro": 0.6, "Relentless Shooter": 0.5, "Formless Shooter": 0.35,
    "Fade Artist": 0.3,
    "Traffic Finisher": 1.0, "Alley-Oop Finisher": 0.8, "Putback Finisher": 0.7, "High Flyer": 0.4,
    "Perfect Lays": 0.3, "Relentless Finisher": 0.3, "Gymnast": 0.2, "Aerial Assault": 0.15,
    "Paint King": 0.6, "Post Footwork": 0.4, "Deep Post Bag": 0.4, "Quick Pass": 0.35, "Dimer": 0.35,
    "Dish Out": 0.2, "Glove": 0.3, "Fast Breaker": 0.5, "Space Maker": 0.2, "Quick Handles": 0.15,
    "Soul Snatcher": 0.1, "Tireless Handles": 0.1, "Whistle Wizard": 0.3,
    "Intimidator": 1.0, "Rim Saver": 1.0, "Lurker": 0.7, "Trampoline": 0.6, "Post Lockdown": 0.8,
    "Rebound Chaser": 0.9, "Iron Screens": 0.6, "Hustler": 0.5, "Locks": 0.5, "Relentless Lockdown": 0.3,
    "Tough Ankles": 0.3, "Navigator": 0.2, "Thief": 0.3,
}
GUARD = {
    "Tunnel Vision": 1.0, "Limitless Shooter": 0.9, "Catch & Pop": 0.6, "Quick Draw": 0.6,
    "Corner Spot-Up": 0.4, "Midrange Maestro": 0.6, "Relentless Shooter": 0.7, "Formless Shooter": 0.9,
    "Fade Artist": 0.6,
    "Traffic Finisher": 0.6, "Alley-Oop Finisher": 0.3, "Putback Finisher": 0.1, "High Flyer": 0.6,
    "Perfect Lays": 0.7, "Relentless Finisher": 0.6, "Gymnast": 0.6, "Aerial Assault": 0.4,
    "Paint King": 0.1, "Post Footwork": 0.1, "Deep Post Bag": 0.1, "Quick Pass": 0.5, "Dimer": 0.6,
    "Dish Out": 0.4, "Glove": 0.6, "Fast Breaker": 0.6, "Space Maker": 1.0, "Quick Handles": 1.0,
    "Soul Snatcher": 0.6, "Tireless Handles": 0.7, "Whistle Wizard": 0.4,
    "Intimidator": 1.0, "Rim Saver": 0.2, "Lurker": 0.3, "Trampoline": 0.2, "Post Lockdown": 0.1,
    "Rebound Chaser": 0.2, "Iron Screens": 0.1, "Hustler": 0.5, "Locks": 0.9, "Relentless Lockdown": 0.6,
    "Tough Ankles": 0.7, "Navigator": 0.5, "Thief": 0.7,
}
WING = {k: round((BIG[k] + GUARD[k]) / 2, 2) for k in BIG}

ATTR_BIG = {"CS": 0.15, "DL": 0.2, "DD": 0.35, "SD": 1.0, "MR": 0.6, "3P": 0.9, "MS": 0.3, "FT": 0.1,
            "PA": 0.2, "BH": 0.15, "PC": 0.3, "ID": 0.7, "PD": 0.5, "LS": 0.5, "ST": 0.15, "BK": 0.8,
            "RB": 0.7, "SP": 1.2, "AC": 0.8, "STR": 0.6, "VT": 0.6, "STA": 0.3}
ATTR_GUARD = {"CS": 0.3, "DL": 0.7, "DD": 0.4, "SD": 0.05, "MR": 0.8, "3P": 1.2, "MS": 0.8, "FT": 0.1,
              "PA": 0.7, "BH": 1.2, "PC": 0.05, "ID": 0.1, "PD": 0.9, "LS": 0.8, "ST": 0.5, "BK": 0.1,
              "RB": 0.1, "SP": 1.2, "AC": 1.0, "STR": 0.2, "VT": 0.5, "STA": 0.4}
ATTR_WING = {k: round((ATTR_BIG[k] + ATTR_GUARD[k]) / 2, 2) for k in ATTR_BIG}

TAKEOVER_VALUE = {
    "Unleash": 6, "Resolve": 5, "Diesel": 10, "Rim Rocker": 9, "Knockdown Shooter": 9, "Paint Controller": 9,
    "Board Hunter": 6, "Post General": 7, "Control Tower": 5, "Hound": 6, "Glue Guy": 6, "Highlight Reel": 8,
    "Downhill": 8, "Crafty Finisher": 7, "Artist": 8, "Smooth Operator": 10, "Fadeaway King": 7, "Team Riser": 7,
}


def defaults() -> list[Profile]:
    base = dict(badge_w=1.0, points_w=0.25, attr_w=0.5, takeover_w=1.0, takeover_value=TAKEOVER_VALUE)
    out = [
        Profile("C_meta", "C", "Best all-round Center for 2v2/3v3 meta: two-way big, badge quality first.",
                badge_value=BIG, attr_weight=ATTR_BIG, **base),
        Profile("C_speed_dunk_shoot", "C",
                "User priority: Center with high Speed, high Standing Dunk and strong shooting, still meta-sound.",
                badge_value={**BIG, "Traffic Finisher": 1.2, "Tunnel Vision": 1.15, "Limitless Shooter": 1.0,
                             "Catch & Pop": 1.0, "Fast Breaker": 0.8, "Hustler": 0.7},
                attr_weight={**ATTR_BIG, "SP": 2.2, "AC": 1.2, "SD": 2.0, "3P": 1.7, "MR": 1.1, "MS": 0.5,
                             "LS": 0.7},
                **base),
        Profile("C_stretch", "C", "Floor-spacing Center: shooting badges + Knockdown Shooter, rim protection second.",
                badge_value={**BIG, "Limitless Shooter": 1.1, "Catch & Pop": 1.1, "Relentless Shooter": 0.8},
                attr_weight={**ATTR_BIG, "3P": 1.8, "MR": 1.2, "SD": 0.6},
                **{**base, "takeover_value": {**TAKEOVER_VALUE, "Knockdown Shooter": 12}}),
        Profile("C_rim_protector", "C", "Anchor: Rim Saver/Intimidator/Rebound Chaser, Paint Controller.",
                badge_value={**BIG, "Rim Saver": 1.3, "Intimidator": 1.2, "Rebound Chaser": 1.1, "Lurker": 0.9},
                attr_weight={**ATTR_BIG, "BK": 1.6, "ID": 1.3, "RB": 1.2, "3P": 0.4},
                **{**base, "takeover_value": {**TAKEOVER_VALUE, "Paint Controller": 12}}),
        Profile("PF_meta", "PF", "Best all-round Power Forward.", badge_value=BIG,
                attr_weight={**ATTR_BIG, "SP": 1.2, "3P": 1.0}, **base),
        Profile("SF_meta", "SF", "Best all-round Small Forward (two-way wing).", badge_value=WING,
                attr_weight=ATTR_WING, **base),
        Profile("SG_meta", "SG", "Best all-round Shooting Guard.", badge_value=GUARD,
                attr_weight={**ATTR_GUARD, "3P": 1.4, "MR": 1.0}, **base),
        Profile("PG_meta", "PG", "Best all-round Point Guard.", badge_value=GUARD,
                attr_weight={**ATTR_GUARD, "BH": 1.4, "PA": 1.0}, **base),
    ]
    return out


def write_defaults() -> None:
    for p in defaults():
        p.save()


if __name__ == "__main__":
    write_defaults()
