"""Command line.  Run `python -m pbopt --help`."""
from __future__ import annotations

import argparse
import json
import sys

from . import caps as capsmod
from . import sim


def _frame(a) -> sim.Frame:
    f = sim.Frame(a.pos, a.height, a.wingspan or a.height, a.weight, a.body, a.anomaly)
    if not sim.valid_frame(f):
        sys.exit(f"invalid frame: {f.label()}")
    return f


def _frame_args(p):
    p.add_argument("--pos", default="C", choices=sim.POSITIONS)
    p.add_argument("--height", type=int, required=True, help="inches, e.g. 84 = 7'0\"")
    p.add_argument("--wingspan", type=int, help="inches (default = height)")
    p.add_argument("--weight", type=int, required=True)
    p.add_argument("--body", default="Normal", choices=sim.BODY_TYPES)
    p.add_argument("--anomaly", default="None")


def cmd_caps(a):
    f = _frame(a)
    c, src = capsmod.get(f, allow_derived=True)
    if not c:
        sys.exit(f"no caps for {f.label()} (not measured yet; run tools/scan_caps.ps1)")
    print(f"{f.label()}   [{src}]   bar budget {sim.budget(c, f.pos)}")
    for k, v in zip(sim.ATTRS, c):
        print(f"  {sim.NAMES[k]:18s} {v}")


def cmd_eval(a):
    f = _frame(a)
    c, src = capsmod.get(f, allow_derived=True)
    if not c:
        sys.exit("no caps for this frame")
    vals = dict(kv.split("=") for kv in a.stats.split(",")) if a.stats else {}
    stats = [25] * sim.N
    for k, v in vals.items():
        stats = sim.set_attribute(stats, c, f.pos, sim.IDX[k.upper()], int(v))
    if a.fill:
        stats = sim.fill_bar(stats, c, f.pos)
    rep = sim.evaluate(f, stats, c)
    print(json.dumps(rep.summary(), indent=1))


def cmd_optimize(a):
    from .meta import Profile
    from . import search
    prof = Profile.load(a.profile)
    if a.min:
        prof.min_stats.update({k.upper(): int(v) for k, v in (kv.split("=") for kv in a.min.split(","))})
    res = search.run(prof, top=a.top, allow_derived=a.derived, note="cli")
    for i, r in enumerate([r for r in res if r["feasible"]][: a.show], 1):
        st = r["stats"]
        print(f"{i:2d}. {r['score']:8.2f}  {r['label']}  BP {r['badge_points']}  "
              f"SP {st['SP']} SD {st['SD']} 3P {st['3P']} MR {st['MR']}  TO {','.join(t for t in r['takeovers'] if t not in ('Unleash','Resolve'))}")


def cmd_research(a):
    from .research.loop import Researcher
    r = Researcher(pos=a.pos, meta=a.meta, priority=a.priority, explorers=a.explorers,
                   per_explorer=a.per_explorer, allow_derived=a.derived)
    r.run(rounds=a.rounds)
    from .report import write_report
    print("report:", write_report(r.tag))


def cmd_report(a):
    from .report import write_report
    print(write_report(a.tag))


def cmd_coverage(a):
    print(json.dumps(capsmod.coverage(), indent=1))
    for pos in sim.POSITIONS:
        rep = capsmod.derive_report(pos)
        if rep["frames_checked"]:
            print(pos, "derived-cap accuracy:", rep)


def cmd_app(a):
    from .app import main
    main()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="pbopt", description="Practical Basketball build optimizer")
    sp = ap.add_subparsers(dest="cmd", required=True)

    p = sp.add_parser("caps", help="show caps of a frame"); _frame_args(p); p.set_defaults(fn=cmd_caps)
    p = sp.add_parser("eval", help="evaluate a build (sliders set like the game)"); _frame_args(p)
    p.add_argument("--stats", help="e.g. SP=85,SD=90,3P=88"); p.add_argument("--fill", action="store_true",
                                                                          help="spend leftover bar")
    p.set_defaults(fn=cmd_eval)
    p = sp.add_parser("optimize", help="best builds for a profile over all measured frames")
    p.add_argument("--profile", default="C_meta"); p.add_argument("--top", type=int, default=40)
    p.add_argument("--show", type=int, default=15); p.add_argument("--min", help="hard floors e.g. SP=85,SD=90")
    p.add_argument("--derived", action="store_true", help="also use derived (unmeasured) frames")
    p.set_defaults(fn=cmd_optimize)
    p = sp.add_parser("research", help="multi-agent research rounds (Haiku/Sonnet/Opus)")
    p.add_argument("--pos", default="C"); p.add_argument("--meta", default="C_meta")
    p.add_argument("--priority", default="C_speed_dunk_shoot"); p.add_argument("--rounds", type=int, default=3)
    p.add_argument("--explorers", type=int, default=3); p.add_argument("--per-explorer", type=int, default=4)
    p.add_argument("--derived", action="store_true")
    p.set_defaults(fn=cmd_research)
    p = sp.add_parser("report", help="write the HTML/Markdown report"); p.add_argument("--tag", default="C_C_speed_dunk_shoot")
    p.set_defaults(fn=cmd_report)
    p = sp.add_parser("coverage", help="which frames have measured caps"); p.set_defaults(fn=cmd_coverage)
    p = sp.add_parser("app", help="open the desktop Build Creator replica"); p.set_defaults(fn=cmd_app)
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
