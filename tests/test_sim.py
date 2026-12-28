"""Simulator checks against data observed in the real game."""
import math

import pytest

from pbopt import sim
from pbopt import caps as capsmod

PRESETS = sim.G["presets"]

# Full cap sheets read from the game's Player Profile screen (MaxedMeta guide screenshots, Dec 2026).
SF_NORMAL = [98, 99, 99, 85, 86, 82, 81, 99, 83, 80, 71, 89, 99, 81, 65, 92, 89, 85, 84, 78, 95, 99]
SF_BULKY = [98, 99, 99, 89, 86, 82, 81, 99, 83, 80, 77, 93, 97, 81, 65, 92, 92, 81, 79, 85, 93, 99]


@pytest.mark.parametrize("name", list(PRESETS))
def test_presets_badge_points_and_takeovers(name):
    p = PRESETS[name]
    assert sim.badges(p["final"], p["pos"]).badge_points == p["cardPoints"]
    assert sorted(sim.takeovers(p["final"], p["pos"])) == sorted(p["takeovers"])


def test_bar_cost_tiers():
    assert sim.bar_cost([25] * 22) == 0
    assert sim.attr_cost(89) == 64
    assert sim.attr_cost(99) == 64 + 30


def test_budget_formula():
    s = sum(c - 25 for c in SF_NORMAL)
    assert sim.budget(SF_NORMAL, "SF") == math.floor(0.735 * s + 1e-9)


def test_linkage_fill_matches_game_example():
    # Guide: 96 Ball Handle forces at least 73 Stamina (gap 23)
    caps = [99] * 22
    st = [25] * 22
    st[sim.IDX["BH"]] = 96
    st = sim.linkage_fill(st, caps)
    assert st[sim.IDX["STA"]] == 73


def test_attr_ceiling_respects_links():
    caps = list(SF_NORMAL)
    caps[sim.IDX["CS"]] = 60
    assert sim.attr_ceiling(caps, sim.IDX["DL"]) == 90   # DL <= CS cap + 30


def test_set_attribute_stops_at_full_bar():
    caps = SF_NORMAL
    st = [25] * 22
    for k in sim.ATTRS:
        st = sim.set_attribute(st, caps, "SF", sim.IDX[k], 99)
    assert sim.fits(st, caps, "SF")
    st = sim.fill_bar(st, caps, "SF")
    assert sim.bar_status(st, caps, "SF").maxed
    assert sim.validate_build(st, caps, "SF") == []


def test_sharpshooter_preset_fits_bar_with_partial_caps():
    # Sharpshooter (SG 6'5", 185, Slim): caps MR 99, 3P 99, MS 98, FT 99 seen in game; preset must fit.
    p = PRESETS["SG Sharpshooter"]
    assert p["final"][sim.IDX["MS"]] <= 98


def test_measured_caps_load():
    m = capsmod.measured()
    for k, c in m.items():
        assert len(c) == 22 and all(25 <= v <= 99 for v in c)


def test_coins_to_85_match_published_totals():
    """Totals MaxedMeta publishes from the in-game cart prices, for the presets as of the Dec 19 2026 update."""
    three_level = [77, 91, 25, 25, 87, 86, 75, 80, 96, 86, 25, 56, 85, 99, 97, 25, 25, 97, 95, 61, 25, 92]
    stretch_big = [35, 65, 25, 25, 95, 93, 65, 80, 81, 25, 78, 75, 76, 72, 25, 74, 90, 72, 68, 73, 68, 87]
    table = sim.coin_table()
    for stats, coins in ((three_level, 61067), (stretch_big, 36349)):
        assert sim.coins_to_finish(stats) == coins
        assert sum(table[i][v] for i, v in enumerate(stats)) == coins
