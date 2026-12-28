"""Custom Build Finder: a local web tool on top of the exact optimizer.

Run:  python -m pbopt.webapp      (opens http://127.0.0.1:8765)

The player picks one or more positions, the badges they want (minimum tier per badge), stat minimums,
optional height/weight/body/anomaly limits, an optional required takeover, and optionally one
stat to push as high as possible.  The server runs the exact MILP search over every frame of
those positions (measured caps where read from the game, model caps elsewhere) and returns the
best builds that satisfy everything, or explains which requirement makes it impossible.
"""
from __future__ import annotations

import json
import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import caps as capsmod
from . import sim
from .meta import Profile, score

WEB = Path(__file__).parent / "web"
ASSET_TYPES = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".png": "image/png",
               ".jpg": "image/jpeg", ".woff": "font/woff", ".woff2": "font/woff2"}
TIERS = ["Bronze", "Silver", "Gold", "Diamond", "Amethyst"]
JOBS: dict[str, dict] = {}
LOCK = threading.Lock()          # one search at a time (each search already uses every core)


# ------------------------------------------------------------------ static game data for the UI
def game_data() -> dict:
    g = sim.G
    badges = []
    for name, b in g["badges"].items():
        badges.append({"name": name, "family": b["family"], "category": sim.BADGE_FAMILY_CAT.get(b["family"], "Other"),
                       "description": b.get("description", ""),
                       "tiers": {t: b["tiers"].get(t) for t in TIERS if b["tiers"].get(t)}})
    tk = []
    desc = g["takeovers"].get("descriptions", {})
    for r in g["takeover_rules"]:
        tk.append({"name": r["name"], "always": r["always"], "paths": r["paths"], "positions": r["positions"],
                   "excludes": r["excludes"], "description": desc.get(r["name"], "")})
    return {"attributes": g["attributes"], "positions": g["positions"], "tiers": TIERS,
            "tierCost": g["tierCost"], "badges": badges, "takeovers": tk, "bodies": sim.BODY_TYPES,
            "rules": {"links": sim.LINKS, "ratio": {p: g["bar"]["K"][p]["ratio"] for p in sim.POSITIONS},
                      "tierBreak": sim.TIER_BREAK, "tier2": sim.TIER2_W},
            "coins": sim.coin_table(),
            "positionNames": getattr(sim, "POSITION_NAMES", {})}


# ------------------------------------------------------------------ solving
def _tier_reachable(caps: list[int], badge: str, tier: str) -> bool:
    for t in TIERS[TIERS.index(tier):]:
        for alt in sim.G["badges"][badge]["tiers"].get(t) or []:
            if all(caps[sim.IDX[a]] >= v for a, v in alt.items()):
                return True
    return False


def _positions(req: dict) -> list[str]:
    """Requested positions, in game order.  Accepts one ("PG") or several (["PG", "PF"])."""
    p = req.get("pos")
    want = [p] if isinstance(p, str) else list(p or [])
    if not want or any(x not in sim.POSITIONS for x in want):
        return []
    return [x for x in sim.POSITIONS if x in want]


def _profile(req: dict, pos: str) -> Profile:
    prof = Profile.load(f"{pos}_meta").derive("custom_ui")
    prof.min_stats = {k: int(v) for k, v in (req.get("min_stats") or {}).items() if v not in (None, "", 0)}
    prof.min_badges = dict(req.get("min_badges") or {})
    prof.require_takeover = req.get("takeover") or None
    ff = {}
    f = req.get("filters") or {}
    for k in ("body", "anomaly"):
        if f.get(k):
            ff[k] = list(f[k])
    for k in ("height", "weight"):
        if f.get(k):
            ff[k] = [int(f[k][0]), int(f[k][1])]
    prof.frame_filter = ff
    aw = dict(prof.attr_weight)
    rank_boost = [4.0, 3.0, 2.2, 1.7, 1.4]
    for r, a in enumerate(req.get("priority") or []):     # ranked: first click = strongest
        f = rank_boost[r] if r < len(rank_boost) else 1.25
        aw[a] = max(1.0 + f / 2, aw.get(a, 1.0) * f)
    for a in req.get("low") or []:                         # only where badges/takeovers need it
        aw[a] = aw.get(a, 1.0) * 0.15
    prof.attr_weight = aw
    return prof


def _candidates(prof: Profile) -> list:
    out = []
    for fr, c, src in capsmod.frames_with_caps(prof.pos, prof=prof):
        if any(c[sim.IDX[a]] < v for a, v in prof.min_stats.items()):
            continue
        if any(not _tier_reachable(c, b, t) for b, t in prof.min_badges.items()):
            continue
        out.append((fr, c, src))
    return out


def _slim(r: dict) -> dict:
    return {k: r[k] for k in ("frame", "label", "stats", "caps", "score", "badge_points", "badges",
                              "takeovers", "caps_source", "feasible")}


def _diagnose(prof: Profile, frames_all: list) -> list[str]:
    """Explain an empty result: which single requirement, removed, makes the caps feasible."""
    msgs = []
    if not frames_all:
        return ["No frame matches your height / weight / body / anomaly limits."]
    reqs = [("stat", a, v) for a, v in prof.min_stats.items()] + [("badge", b, t) for b, t in prof.min_badges.items()]
    for a, v in prof.min_stats.items():
        best = max(c[sim.IDX[a]] for _, c, _ in frames_all)
        if best < v:
            msgs.append(f"{sim.NAMES.get(a, a)} {v} is above every cap for this position/filters (max cap {best}).")
    for b, t in prof.min_badges.items():
        if not any(_tier_reachable(c, b, t) for _, c, _ in frames_all):
            msgs.append(f"{b} {t} cannot be reached by any frame's caps.")
    if msgs:
        return msgs
    for kind, k, v in reqs:
        ok = 0
        for _, c, _ in frames_all:
            good = True
            for kind2, k2, v2 in reqs:
                if (kind2, k2) == (kind, k):
                    continue
                if kind2 == "stat" and c[sim.IDX[k2]] < v2:
                    good = False; break
                if kind2 == "badge" and not _tier_reachable(c, k2, v2):
                    good = False; break
            ok += good
        if ok:
            name = sim.NAMES.get(k, k) if kind == "stat" else k
            msgs.append(f"Without '{name} {v}' the caps allow {ok} frames.")
    return msgs or ["Every requirement is reachable on its own, but together they exceed the upgrade budget "
                    "(bar) or linkage limits. Lower one requirement."]


def _takeover_allowed(name: str, pos: str) -> bool:
    return any(t["name"] == name and (not t["positions"] or pos in t["positions"]) and pos not in (t["excludes"] or [])
               for t in sim.G["takeover_rules"])


def solve(req: dict, job: dict) -> None:
    """Search every requested position, then rank all builds together.

    Each position has its own meta weights, so raw scores of two positions cannot be compared.
    The shared list is ordered by the pushed stats first, then by the build's average score
    under the weights of every position in the search (the same yardstick for every build).
    """
    poss = _positions(req)
    job["frames"] = 0
    parts = []
    for i, pos in enumerate(poss):
        sub: dict = _Stage(job, f"{pos}: " if len(poss) > 1 else "", job["frames"])
        if req.get("takeover") and not _takeover_allowed(req["takeover"], pos):
            sub["result"] = {"builds": [], "frames": 0, "why": [f"{req['takeover']} is not available to {pos}."]}
        else:
            _solve_pos(req, pos, sub)
        parts.append((pos, sub["result"]))
    profs = [_profile(req, p) for p in poss]
    builds = []
    for pos, r in parts:
        for b in r["builds"]:
            stats = [b["stats"][k] for k in sim.ATTRS]
            b["shared_score"] = round(sum(score(stats, pos, p).total for p in profs) / len(profs), 3)
            builds.append(b)
    maxi = req.get("maximize") or []
    maxi = [maxi] if isinstance(maxi, str) else maxi
    if len(poss) > 1:
        builds.sort(key=lambda b: ([b["stats"][a] for a in maxi], b["shared_score"]), reverse=True)
    job["result"] = {
        "builds": builds, "frames": job["frames"], "positions": poss,
        "by_pos": [{"pos": p, "frames": r["frames"], "count": len(r["builds"]), "why": r.get("why"),
                    "maximized": r.get("maximized")} for p, r in parts],
        "maximized": parts[0][1].get("maximized") if len(parts) == 1 else None,
        "why": [w if len(parts) == 1 else f"{p}: {w}" for p, r in parts for w in r.get("why") or []]}


class _Stage(dict):
    """One position's job: passes its progress on to the job the page is watching."""

    def __init__(self, job: dict, prefix: str, frames_before: int):
        super().__init__()
        self._job, self._prefix, self._before = job, prefix, frames_before

    def __setitem__(self, k, v):
        super().__setitem__(k, v)
        if k == "stage":
            self._job["stage"] = self._prefix + v
        elif k == "frames":
            self._job["frames"] = self._before + v


def _solve_pos(req: dict, pos: str, job: dict) -> None:
    from . import search         # loads numpy and scipy, which only a search needs
    prof = _profile(req, pos)
    top = int(req.get("top") or 10)
    job["stage"] = "filtering frames"
    frames_all = capsmod.frames_with_caps(prof.pos, prof=prof)
    cand = _candidates(prof)
    job["frames"] = len(cand)
    maxi = req.get("maximize") or []
    if isinstance(maxi, str):
        maxi = [maxi]
    achieved = []
    if not cand:
        job["result"] = {"builds": [], "why": _diagnose(prof, frames_all), "frames": 0}
        return
    res = None
    for attr in maxi:            # lexicographic: push #1 to its max, then #2 without lowering #1, ...
        floor0 = prof.min_stats.get(attr, 25)
        vals = sorted({c[sim.IDX[attr]] for _, c, _ in cand if c[sim.IDX[attr]] >= floor0}, reverse=True)
        lo, hi, best = 0, len(vals) - 1, None
        while lo <= hi:
            mid = (lo + hi) // 2
            v = vals[mid]
            job["stage"] = f"pushing {sim.NAMES.get(attr, attr)}: testing >= {v}"
            p = Profile.from_dict(prof.to_dict())
            p.min_stats = {**prof.min_stats, attr: v}
            sub = [x for x in cand if x[1][sim.IDX[attr]] >= v]
            r = [x for x in search.run(p, top=top, frames=sub, save=False) if x["feasible"]]
            if r:
                best = (v, r); hi = mid - 1
            else:
                lo = mid + 1
        if best is None:
            job["result"] = {"builds": [], "why": _diagnose(prof, frames_all), "frames": len(cand)}
            return
        v, res = best
        achieved.append({"attr": attr, "value": v})
        prof.min_stats = {**prof.min_stats, attr: v}            # lock it in for the next one
        cand = [x for x in cand if x[1][sim.IDX[attr]] >= v]
    if res is None:
        job["stage"] = f"optimizing {len(cand)} frames"
        res = [r for r in search.run(prof, top=top, frames=cand, save=False) if r["feasible"]]
    if not res:
        job["result"] = {"builds": [], "why": _diagnose(prof, frames_all), "frames": len(cand)}
        return
    job["result"] = {"builds": [_slim(r) for r in res[:top]], "frames": len(cand),
                     "maximized": achieved or None}


def _run_job(jid: str, req: dict) -> None:
    job = JOBS[jid]
    with LOCK:
        job["status"] = "running"
        t = time.time()
        try:
            solve(req, job)
            job["status"] = "done"
        except Exception as e:  # report to the page instead of dying silently
            job["status"] = "error"
            job["error"] = f"{type(e).__name__}: {e}"
        job["seconds"] = round(time.time() - t, 1)


# ------------------------------------------------------------------ Player Upgrade replica
def _frame(d: dict) -> sim.Frame:
    return sim.Frame(d["pos"], int(d["height"]), int(d["wingspan"]), int(d["weight"]), d["body"], d["anomaly"])


def evaluate(d: dict) -> dict:
    """Everything the Player Upgrade screen shows for a frame + stats."""
    fr = _frame(d["frame"])
    caps, src = capsmod.get(fr)
    if not caps:
        return {"error": "no caps for this frame"}
    stats = [max(25, min(int(v), 99)) for v in (d.get("stats") or [25] * sim.N)]
    if d.get("set") is not None:
        i, target = int(d["set"][0]), int(d["set"][1])
        stats = sim.set_attribute(stats, caps, fr.pos, i, target)
    if d.get("fill"):
        stats = sim.fill_bar(stats, caps, fr.pos)
    bar = sim.bar_status(stats, caps, fr.pos)
    br = sim.badges(stats, fr.pos)
    fam = {}
    for name, tier in br.unlocked.items():
        cat = sim.BADGE_FAMILY_CAT.get(sim.G["badges"][name]["family"], "Other")
        fam.setdefault(cat, []).append({"name": name, "tier": tier})
    for v in fam.values():
        v.sort(key=lambda b: (-TIERS.index(b["tier"]), b["name"]))
    nxt = [n for n in sim.next_tier_gaps(stats)
           if all(stats[sim.IDX[k]] + v <= caps[sim.IDX[k]] for k, v in n["needs"].items())]
    return {"frame": d["frame"], "label": fr.label() if hasattr(fr, "label") else "", "caps": caps,
            "caps_source": src, "stats": stats,
            "bar": {"display": bar.display, "maxed": bar.maxed, "score": round(bar.score, 2)},
            "badge_points": br.badge_points, "by_category": br.by_category, "badges": fam,
            "takeovers": sim.takeovers(stats, fr.pos), "next": nxt, "errors": sim.validate_build(stats, caps, fr.pos)}


# ------------------------------------------------------------------ cap table for live explanations
_LIMITS: dict = {}


def limits(pos: str) -> dict:
    """Every frame's caps for a position, compact, so the page can explain a setup live."""
    if pos not in _LIMITS:
        bodies, anoms = list(sim.BODY_TYPES), sorted({f.anomaly for f, _, *_ in capsmod.frames_with_caps(pos)})
        rows = []
        for f, c, *src in capsmod.frames_with_caps(pos):
            rows.append([f.height, f.wingspan, f.weight, bodies.index(f.body), anoms.index(f.anomaly),
                         1 if (src and src[0] == "measured") else 0] + list(c))
        _LIMITS[pos] = {"pos": pos, "bodies": bodies, "anomalies": anoms,
                        "cols": ["h", "ws", "w", "body", "anom", "measured"] + list(sim.ATTRS), "rows": rows}
    return _LIMITS[pos]


# ------------------------------------------------------------------ build it in the game
AUTO = {"job": None}


def autobuild_job(d: dict, job: dict) -> None:
    import sys as _sys
    _sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import autobuild as ab
    fr = _frame(d["frame"])
    stats = [int(x) for x in d["stats"]]
    job["log"] = []

    def log(m, progress=None):
        job["stage"] = m
        job["log"].append(m)
        if progress is not None:
            job["progress"] = progress
    try:
        job["result"] = ab.autobuild(fr, stats, log=log)
        job["status"] = "done"
    except ab.Stop as e:
        job["status"], job["error"] = "error", str(e)
    except Exception as e:  # noqa: BLE001
        job["status"], job["error"] = "error", f"{type(e).__name__}: {e}"


# ------------------------------------------------------------------ HTTP
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            return self._send(200, (WEB / "index.html").read_bytes(), "text/html; charset=utf-8")
        if self.path.split("?")[0] in ("/explorer", "/explorer.html"):
            root = Path(__file__).resolve().parent.parent
            f = next((p for p in (root / "reports" / "Build_Explorer.html", root / "docs" / "explorer.html") if p.exists()), None)
            if f:
                return self._send(200, f.read_bytes(), "text/html; charset=utf-8")
        if self.path.split("?")[0] in ("/upgrade", "/upgrade.html"):
            return self._send(200, (WEB / "upgrade.html").read_bytes(), "text/html; charset=utf-8")
        if self.path.split("?")[0] in ("/best", "/best.html"):
            return self._send(200, (WEB / "best.html").read_bytes(), "text/html; charset=utf-8")
        if self.path.startswith("/assets/"):
            root = (WEB / "assets").resolve()
            f = (root / self.path[8:].split("?")[0]).resolve()
            if f.is_relative_to(root) and f.is_file() and f.suffix in ASSET_TYPES:
                return self._send(200, f.read_bytes(), ASSET_TYPES[f.suffix])
            return self._send(404, {"error": "not found"})
        if self.path.startswith("/api/limits/"):
            pos = self.path.rsplit("/", 1)[1].upper()
            if pos not in sim.POSITIONS:
                return self._send(404, {"error": "unknown position"})
            return self._send(200, limits(pos))
        if self.path == "/api/data":
            return self._send(200, game_data())
        if self.path.startswith("/api/job/"):
            job = JOBS.get(self.path.rsplit("/", 1)[-1])
            return self._send(200 if job else 404, job or {"error": "no such job"})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path == "/api/autobuild":
            n = int(self.headers.get("Content-Length") or 0)
            d = json.loads(self.rfile.read(n) or b"{}")
            cur = AUTO["job"]
            if cur and JOBS.get(cur, {}).get("status") == "running":
                return self._send(409, {"error": "a build is already being made in the game"})
            jid = uuid.uuid4().hex[:10]
            JOBS[jid] = {"status": "running", "stage": "starting", "t0": time.time(), "kind": "autobuild"}
            AUTO["job"] = jid
            threading.Thread(target=autobuild_job, args=(d, JOBS[jid]), daemon=True).start()
            return self._send(200, {"job": jid})
        if self.path == "/api/eval":
            n = int(self.headers.get("Content-Length") or 0)
            try:
                return self._send(200, evaluate(json.loads(self.rfile.read(n) or b"{}")))
            except Exception as e:
                return self._send(400, {"error": f"{type(e).__name__}: {e}"})
        if self.path != "/api/solve":
            return self._send(404, {"error": "not found"})
        n = int(self.headers.get("Content-Length") or 0)
        req = json.loads(self.rfile.read(n) or b"{}")
        if not _positions(req):
            return self._send(400, {"error": "bad position"})
        jid = uuid.uuid4().hex[:10]
        JOBS[jid] = {"id": jid, "status": "queued", "stage": "queued", "request": req}
        threading.Thread(target=_run_job, args=(jid, req), daemon=True).start()
        self._send(200, {"job": jid})


class Server(ThreadingHTTPServer):
    allow_reuse_address = False      # on Windows, reuse lets two copies silently share one port


def _listen(port: int) -> Server:
    """Bind the first free port from `port` up (Windows may hold or reserve the default one)."""
    for p in range(port, port + 20):
        try:
            return Server(("127.0.0.1", p), Handler)
        except OSError:
            continue
    return Server(("127.0.0.1", 0), Handler)


def main(port: int = 8765, open_browser: bool = True):
    srv = _listen(port)
    port = srv.server_address[1]
    url = f"http://127.0.0.1:{port}/"
    print("Build Finder running at", url, flush=True)
    if open_browser:
        webbrowser.open(url)
    srv.serve_forever()


if __name__ == "__main__":
    import sys
    main(open_browser="--no-browser" not in sys.argv)
