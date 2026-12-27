# Practical Basketball Build Optimizer

An AI-assisted research system that finds the strongest builds in the Roblox game
**[ALPHA] Practical Basketball** (place 80681221431821).

**Website:** https://gorkiihardo-beep.github.io/practical-basketball-builds/

The website runs the Build Finder, Player Upgrade and Build Explorer pages fully in your browser. It
has no server and nothing to install. "Build in game" is only in the desktop app. This is a fan
project, not affiliated with the game or Roblox; badge icons and game images belong to their owners.

It has three layers:

1. **Build Creator replica** (`pbopt/sim.py`, `pbopt/app.py`): the game's build rules, reproduced
   exactly. That means caps, linked attributes, the build bar, badge tiers, badge points, takeovers,
   animations, leveling and coin costs.
2. **Exact optimizer** (`pbopt/optimize.py`, `pbopt/search.py`): for every body frame, it finds the
   provably best stat line for a scoring profile. It uses a mixed-integer program (HiGHS). Search
   runs in three stages: an LP bound on every frame, MILP on the most promising frames, then an
   exact re-solve of the leaders.
3. **Multi-agent research loop** (`pbopt/research/`), which runs in rounds:
   - **Haiku** explorers propose many experiments: weight tweaks, hard floors, badge or takeover
     targets, and frame regions.
   - The engine solves each experiment over every frame, which means thousands of builds per
     experiment.
   - **Sonnet** compares the shortlist and names archetypes, trade-offs and red flags.
   - **Opus** picks the champions and revises the meta model when the evidence supports it. Then it
     writes the next round's directives.

   State persists in `runs/`, so later rounds build on what earlier rounds learned.

## Where the numbers come from

| Data | Source | Accuracy |
|---|---|---|
| Attribute caps for every frame | Read straight off the game's **Player Profile** screen by `tools/scan_caps.py`. The tool clicks through every frame and matches digit glyphs pixel by pixel against templates. | Exact. Every read must be identical on two consecutive grabs. Two independent readers agreed on every overlapping frame. |
| Bar formula, linkages, badge thresholds, takeover requirements, leveling, coins | Game tables as mirrored by the MaxedMeta builder (checked against the game for the Dec 6 2026 update) | The simulator reproduces the badge points and takeover lists of all 20 in-game presets exactly (`tests/`). |
| Meta value of badges, takeovers and attributes | Community meta (badge guides and tier lists), then revised by the Opus director during research | A model. It is versioned and can be inspected in `runs/state/*/meta_learned.json`. |

## Quick start

```
python -m pip install numpy scipy pillow pytest      # already present on this PC
python -m pytest -q tests                            # simulator checks
python -m pbopt coverage                             # which frames have measured caps
python -m pbopt app                                  # desktop Build Creator replica
python -m pbopt caps --pos C --height 84 --wingspan 89 --weight 260 --body Slim --anomaly Agility
python -m pbopt eval --pos C --height 84 --weight 260 --stats SP=85,SD=90,3P=88 --fill
python -m pbopt optimize --profile C_speed_dunk_shoot --min SP=80,SD=90
python -m pbopt research --rounds 3                  # Haiku/Sonnet/Opus loop (uses the `claude` CLI)
python -m pbopt report                               # reports/<tag>.md and .html
```

The agents use, in order, the Anthropic SDK (if `ANTHROPIC_API_KEY` is set), the logged-in
`claude` CLI, or an offline heuristic. Set `PBOPT_LLM=offline` to force the offline heuristic.
`PBOPT_WORKERS` limits CPU use.

## Measuring caps for another position

Open the game and go to **Create your own**, then the **Player Profile** screen. Maximise Roblox on
the 3440x1440 monitor, then run:

```
python tools/scan_caps.py --pos PG --out runs/scans/PG_full.jsonl
python tools/import_caps.py runs/scans/PG_full.jsonl
```

The scan resumes where it stopped and skips frames it has already read. A full position takes about
2 hours. For another resolution, adjust the layout constants in `tools/screen.py`.

## Profiles

`pbopt/data/profiles/*.json` holds `C_meta`, `C_speed_dunk_shoot` (the user's priority),
`C_stretch`, `C_rim_protector`, and a `*_meta` profile for PG, SG, SF and PF. A build's
**robustness** is its average percentage of the best score across every role profile for its
position. A build that is strong in every lens is a meta build. A build that is strong in only one
lens is a niche build.

## Build Finder (custom builds)

Double-click `Build Finder.bat` (or run `python -m pbopt.webapp`), then use the page that opens at http://127.0.0.1:8765.

- Pick one or more positions, optional height, weight, body type and anomaly limits, and an optional required takeover.
- Click a star for the minimum tier you want on each badge. Hover a badge name to see each tier's requirements.
- Enter stat minimums. ★ gives a stat priority; ▲ pushes one stat as high as it can go while everything else still holds.
- **Find builds** runs the exact optimizer over every frame of those positions. It shows the best builds with full stats, caps, badges and takeovers.
- As you set stats and badges, the number beside every other stat drops to the highest value still possible with your picks, and badge tiers that no longer fit fade out. These limits are exact (`pbopt/web/assets/reach.js`, checked against the solver in `tests/test_reach.py`).
- If no build can meet every requirement, the page says which requirement is the blocker.
- Each result is tagged with where its caps come from: "caps read from game" (measured on the Player Profile screen) or "caps predicted" (from the linear cap model; about 1 value in 125 is off by 1). Before finalizing a build with predicted caps, read its frame in-game with `tools/scan_caps.py --list`.

Ground-truth checks against the live game: on a user-made maxed Center (6'10"/7'0", 290 lb, Normal, Agility), the simulator matched the game exactly on every check:
- all 22 caps;
- the badge count per family (Finishing 3, Shooting 0, Playmaking 8, Defense 9);
- the 106 badge points;
- the 5 available takeovers (Resolve, Diesel, Board Hunter, Unleash, Rim Rocker).

## Website (GitHub Pages)

`docs/` is the published site. It is generated, so do not edit it by hand. After changing the pages,
the solver or the cap data, rebuild it, then commit and push:

```
python tools/make_site.py
```

The pages come from `pbopt/web`. `site_src/engine.js` replaces the local server: it runs the same Python
code in the browser with [Pyodide](https://pyodide.org), using several workers for the search.
To try it locally, run `python -m http.server 8000 -d docs` and open http://127.0.0.1:8000/.
