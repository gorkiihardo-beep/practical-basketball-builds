"""Build the static website (GitHub Pages) into docs/.   Run: python tools/make_site.py

The pages are the desktop app's own pages.  site_src/engine.js replaces the local server: it runs the
same Python code in the visitor's browser.
"""
from __future__ import annotations

import json
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pbopt import caps, sim, webapp  # noqa: E402

OUT = ROOT / "docs"
MODULES = ["__init__", "sim", "meta", "caps", "optimize", "search", "webapp"]


def main():
    explorer = ROOT / "reports" / "Build_Explorer.html"
    page = (explorer if explorer.exists() else OUT / "explorer.html").read_bytes()
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "data" / "limits").mkdir(parents=True)
    (OUT / ".nojekyll").touch()
    (OUT / "explorer.html").write_bytes(page)
    shutil.copytree(ROOT / "pbopt" / "web" / "assets", OUT / "assets")
    for name in ("index.html", "upgrade.html", "best.html"):
        s = (ROOT / "pbopt" / "web" / name).read_text(encoding="utf-8")
        tag = '<script src="assets/ui.js"></script>'
        assert s.count(tag) == 1, name
        (OUT / name).write_text(s.replace(tag, tag + '\n<script src="engine.js"></script>'), encoding="utf-8", newline="\n")
    for name in ("engine.js", "worker.js"):
        shutil.copy(ROOT / "site_src" / name, OUT / name)
    (OUT / "data" / "data.json").write_text(json.dumps(webapp.game_data()), encoding="utf-8")
    for pos in sim.POSITIONS:
        assert all(src != "derived" for _, _, src in caps.frames_with_caps(pos)), pos
        (OUT / "data" / "limits" / f"{pos}.json").write_text(json.dumps(webapp.limits(pos), separators=(",", ":")), encoding="utf-8")
    with zipfile.ZipFile(OUT / "pbopt.zip", "w", zipfile.ZIP_DEFLATED) as z:
        def add(path: Path, name: str):       # fixed date, so an unchanged build gives an identical file
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, path.read_bytes())
        for m in MODULES:
            add(ROOT / "pbopt" / f"{m}.py", f"pbopt/{m}.py")
        add(ROOT / "pbopt" / "data" / "gamedata.json", "pbopt/data/gamedata.json")
        for pos in sim.POSITIONS:
            add(ROOT / "pbopt" / "data" / "profiles" / f"{pos}_meta.json", f"pbopt/data/profiles/{pos}_meta.json")
        add(ROOT / "site_src" / "browser.py", "browser.py")
    print(f"docs/: {sum(f.stat().st_size for f in OUT.rglob('*') if f.is_file()) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
