"""The Best Builds page must only show legal builds, and its generated data must be up to date."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import make_best  # noqa: E402

PICKS = json.loads(make_best.PICKS.read_text(encoding="utf-8"))


def test_every_pick_is_legal_and_the_page_is_current():
    want = [make_best.build(p) for p in PICKS["builds"]]          # stops if a build breaks a rule
    page = json.loads(make_best.OUT.read_text(encoding="utf-8").split("const BEST=", 1)[1].strip().rstrip(";"))
    assert page == json.loads(json.dumps({"intro": PICKS["intro"], "builds": want}))


def test_every_position_has_picks_and_one_top_pick():
    pos = [p["frame"][0] for p in PICKS["builds"]]
    assert set(pos) == {"PG", "SG", "SF", "PF", "C"}
    assert sum(p.get("pick") == "Best overall" for p in PICKS["builds"]) == 1
    assert PICKS["builds"][0]["pick"] == "Best overall"
