# Practical Basketball Build Finder

Find the best build for the way you want to play in the Roblox game **Practical Basketball**.

### [Open the Build Finder](https://gorkiihardo-beep.github.io/practical-basketball-builds/)

It runs in your browser. There is nothing to install.

| Page | What it does |
|---|---|
| [Build Finder](https://gorkiihardo-beep.github.io/practical-basketball-builds/) | Pick the stats and badges you want and get the best builds that have them |
| [Player Upgrade](https://gorkiihardo-beep.github.io/practical-basketball-builds/upgrade.html) | Try a build on a copy of the game's upgrade screen before you make it |
| [Best Builds](https://gorkiihardo-beep.github.io/practical-basketball-builds/best.html) | Four strong builds for each position, ready to copy |
| [Build Explorer](https://gorkiihardo-beep.github.io/practical-basketball-builds/explorer.html) | Sort, filter and chart 69,120 finished builds |

## Using the Build Finder

1. Pick one or more positions. You can also limit height, weight, body type and anomaly.
2. Set the lowest value you accept on any stat, and the lowest tier you want on any badge.
3. Press **Find builds**.

As you pick, the number beside each stat drops to the highest value it can still reach with your
other picks. Orange means your picks lowered it. Badge tiers that no longer fit fade out.

Picking a badge fills in the stats it needs, in green. It works the other way too: badges your stats
already give light up, and badges you are part of the way to say what is still missing.

| Button | Meaning |
|---|---|
| ▲ | Push this stat as high as it can go |
| ★ | This stat matters more |
| ▼ | This stat matters less |

Every build shows **Coins to 85**: the in-game coins to take a new character (60 overall) to 85 overall,
where every stat is at its planned value.

If nothing fits, the page tells you what is in the way. A search usually takes from a few seconds to a
couple of minutes, depending on your computer and how much you narrow it down.

## How it works

- **Game rules.** `pbopt/sim.py` copies the build rules: stat caps, linked stats, the upgrade bar, badge
  tiers, badge points and takeovers.
- **Solver.** `pbopt/optimize.py` works out the best way to spend the upgrade bar on a frame (a
  height, wingspan, weight, body type and anomaly), using integer programming (HiGHS).
- **Search.** `pbopt/search.py` estimates every frame that fits your picks, then solves the most
  promising ones fully.

## How accurate it is

| Data | Where it comes from |
|---|---|
| Stat caps | 12,781 of the 45,000 frames were read from the game's Player Profile screen. The rest are predicted from those; about 1 value in 125 is off by 1. Every result says which kind it uses. |
| Upgrade bar, linked stats, badge and takeover requirements | The game's tables as listed by the MaxedMeta builder, checked against the game for the December 6, 2026 update |
| Coin prices | The game's cart prices from November 23 to 24, 2026, as published by [MaxedMeta](https://maxedmeta.com/practical-basketball/guides/coins-and-upgrades/), which says they still hold for the December 19 update |
| Build score | Community badge guides and tier lists. It is an opinion about what is strong, not game data. |

The game is in alpha, so an update can change these numbers. One known mismatch: some Agility Centers
have a lower Lateral Speed cap in the game than shown here. Check a build in the game before you spend
anything on it.

## Run it on your computer

You need Python 3.11 or newer.

```
python -m pip install numpy scipy pillow
python -m pbopt.webapp
```

This opens the same pages at http://127.0.0.1:8765. On Windows you can double-click `Build Finder.bat`.

The desktop version also has **Build in game**, which clicks through the build creator for you. It
needs Windows and a 3440x1440 main monitor, and it takes over your mouse while it runs.

There are commands too:

```
python -m pbopt caps --pos C --height 84 --wingspan 89 --weight 260 --body Slim --anomaly Agility
python -m pbopt eval --pos C --height 84 --weight 260 --stats SP=85,SD=90,3P=88 --fill
python -m pbopt optimize --profile C_speed_dunk_shoot --min SP=80,SD=90
```

## For developers

Run the tests (one of them also needs Node.js):

```
python -m pip install pytest
python -m pytest -q tests
```

**Update the website.** `docs/` is generated, so do not edit it by hand. Change `pbopt/web` or the
solver, run this, then commit and push:

```
python tools/make_site.py
```

The website has no server. `site_src/engine.js` runs the same Python code in the visitor's browser with
[Pyodide](https://pyodide.org).

**Change the Best Builds page.** Edit `tools/best_picks.json`, then run `python tools/make_best.py` before
`make_site.py`. It works out the badges and caps, and stops if a build breaks a game rule. To test ideas from
the command line, see `python tools/build_lab.py --help`.

**Read more caps from the game.** Open the Player Profile screen with Roblox maximised on a 3440x1440
monitor, then run:

```
python tools/scan_caps.py --pos PG --out runs/scans/PG_full.jsonl
python tools/import_caps.py runs/scans/PG_full.jsonl
```

A full position takes about 2 hours. The scan picks up where it stopped.

## License

All rights reserved. You may use the website and read the code here, but you may not copy, change or
distribute the code without written permission. See [LICENSE](LICENSE). To ask for permission,
[open an issue](https://github.com/gorkiihardo-beep/practical-basketball-builds/issues).

## Credits

This is a fan project. It is not affiliated with Practical Basketball or Roblox. Badge icons and game
images belong to their owners.
