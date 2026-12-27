"""Runs the Build Finder inside a web page (Pyodide), with no server.

The page has one coordinator and several solver workers.  webapp.solve() is ordinary blocking code,
so the coordinator cannot wait for the solvers in the middle of it.  Instead, step() runs solve()
until it needs solver results it does not have, hands that work to the page, and starts again once
the page has fed the results back.  Finished work is remembered, so each restart is quick.
"""
import json

from pbopt import caps, sim, webapp

MEASURED: dict = {}
MODEL: dict = {}
caps.measured = lambda: MEASURED
caps.model = lambda: MODEL


def load_position(text: str) -> None:
    """Add one position's cap table (data/limits/<pos>.json)."""
    d = json.loads(text)
    for h, ws, w, b, a, meas, *c in d["rows"]:
        (MEASURED if meas else MODEL)[(d["pos"], h, ws, w, d["bodies"][b], d["anomalies"][a])] = c


def evaluate(text: str) -> str:
    return json.dumps(webapp.evaluate(json.loads(text)))


# ------------------------------------------------------------------ solver worker
def work(text: str) -> str:
    from pbopt import search
    t = json.loads(text)
    search._init(t["profile"], t["gap"])
    fn = search._bound if t["fn"] == "_bound" else search._solve
    return json.dumps([fn(x) for x in t["tasks"]], default=float)


# ------------------------------------------------------------------ coordinator
class Need(BaseException):
    """solve() needs solver results that have not been computed yet."""


class Search:
    def __init__(self, req: dict):
        from pbopt import search
        self.req, self.search, self.run = req, search, _RUN or search.run
        self.runs, self.maps, self.frames = [], [], {}

    def _frames(self, pos, allow_derived=True, prof=None):
        key = (pos, json.dumps(prof.frame_filter, sort_keys=True) if prof else "")
        if key not in self.frames:
            self.frames[key] = _FRAMES(pos, allow_derived, prof)
        return self.frames[key]

    def _run(self, *a, **k):
        self.n_run += 1
        if self.n_run > len(self.runs):
            self.n_map = 0
            self.runs.append(self.run(*a, **k))
            self.maps = []
        return self.runs[self.n_run - 1]

    def _pool_map(self, tasks, prof, gap, workers, fn=None):
        if not tasks:
            return []
        self.n_map += 1
        if self.n_map > len(self.maps):
            raise Need({"fn": "_bound" if fn is self.search._bound else "_solve", "profile": prof.to_dict(),
                        "gap": gap, "tasks": tasks})
        return self.maps[self.n_map - 1]

    def step(self) -> dict:
        self.n_run = self.n_map = 0
        self.search.run, self.search._pool_map, caps.frames_with_caps = self._run, self._pool_map, self._frames
        job: dict = {}
        try:
            webapp.solve(self.req, job)
        except Need as e:
            self.need = e.args[0]
            return {"stage": job.get("stage"), "frames": job.get("frames"), "fn": self.need["fn"], "count": len(self.need["tasks"])}
        finally:
            caps.frames_with_caps = _FRAMES
        return {"stage": job.get("stage"), "frames": job.get("frames"), "result": job["result"]}


_FRAMES = caps.frames_with_caps
_RUN = None
SEARCH: Search | None = None


def start(text: str) -> str:
    global SEARCH, _RUN
    from pbopt import search
    _RUN = _RUN or search.run
    SEARCH = Search(json.loads(text))
    return json.dumps(SEARCH.step(), default=float)


def chunk(i: int, size: int) -> str:
    return json.dumps({**SEARCH.need, "tasks": SEARCH.need["tasks"][i:i + size]}, default=float)


def feed(parts) -> str:
    """Take the solved chunks, in order, and carry on."""
    SEARCH.maps.append([r for p in parts for r in json.loads(p)])
    return json.dumps(SEARCH.step(), default=float)
