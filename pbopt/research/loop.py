"""Iterative multi-agent build research.

One round:
  1. Haiku explorers  - each proposes several experiments (profile tweaks, hard floors,
                        badge/takeover targets, frame regions).  Cheap and many.
  2. Engine           - every experiment is solved over every measured frame
                        (LP screen -> MILP -> exact refine).  Thousands of builds each.
  3. Candidate pool   - all top builds are re-scored under the canonical META profile
                        and the PRIORITY profile, so rankings are comparable.
  4. Sonnet analyst   - compares the shortlist: archetypes, trade-offs, what wins and why.
  5. Opus director    - picks the strongest builds, revises the META weights when the
                        evidence says so (learning), and writes the next directives.
State (pool, journal, learned profile, champions) persists in runs/, so later
rounds and later sessions continue from what was learned.
"""
from __future__ import annotations

import concurrent.futures as cf
import hashlib
import json
import random
import time
from pathlib import Path

from .. import sim, search
from ..meta import Profile, score
from . import llm

ROOT = Path(__file__).resolve().parents[2]
STATE_DIR = ROOT / "runs" / "state"

ATTR_DOC = ", ".join(f"{k}={sim.NAMES[k]}" for k in sim.ATTRS)
TIER_DOC = " < ".join(sim.TIERS)


def _badge_doc(pos: str) -> str:
    lines = []
    for n in sim.BADGE_NAMES:
        b = sim.BADGES[n]
        if b.get("pointsOnly"):
            continue
        ti = {t: b["tiers"][t] for t in sim.TIERS if b["tiers"].get(t)}
        lines.append(f"- {n} [{sim.badge_category(n)}]: " +
                     "; ".join(f"{t} " + " or ".join(",".join(f"{k}{v}" for k, v in r.items()) for r in rs)
                               for t, rs in ti.items()))
    return "\n".join(lines)


def _takeover_doc(pos: str) -> str:
    out = []
    for r in sim.TAKEOVERS:
        if not sim.takeover_allowed(r, pos):
            continue
        req = "always" if r["always"] else " or ".join(",".join(f"{k}{v}" for k, v in p.items()) for p in r["paths"])
        out.append(f"- {r['name']}: {req}")
    return "\n".join(out)


def game_brief(pos: str) -> str:
    pr = sim.position_rules(pos)
    return (
        f"GAME: Roblox 'Practical Basketball' Build Creator. Position {pos} ({sim.POSITION_NAMES[pos]}).\n"
        f"Frame: height {sim.fmt_height(pr['height'][0])}-{sim.fmt_height(pr['height'][1])}, wingspan = height+0..5in, "
        f"weight {pr['weight'][0]}-{pr['weight'][1]} lbs (step 5), body {sim.BODY_TYPES}, anomaly {pr['anomalies']}.\n"
        "The frame sets every attribute cap (measured in game). Attributes start at 25. Bar: 1/pt up to 89, 3/pt above 89; "
        f"budget = floor({sim.G['bar']['K'][pos]['ratio']} * sum(cap-25)). Build must max the bar.\n"
        "Linked: DL drags CS (gap30), DD drags VT (20), MR<->3P (30), MR->MS (30), MR->FT (45), 3P<->MS (60), BH->STA (23), "
        "SP<->AC (30), SP<->LS (30).\n"
        f"Attributes: {ATTR_DOC}.\nBadge tiers {TIER_DOC} worth 1/3/6/10/15; badge points = floor(total * "
        f"{pr['badgeMultiplier']}).\nBADGES (tier: requirement lines, any line suffices):\n{_badge_doc(pos)}\n"
        f"TAKEOVERS available at {pos} (one equipped):\n{_takeover_doc(pos)}\n"
    )


EXPERIMENT_SCHEMA = """Return ONLY JSON: {"experiments":[{
 "name": "short_snake_case",
 "hypothesis": "one sentence: why this could find a stronger build",
 "base": "META" or "PRIORITY",
 "attr_weight": {"SP": 2.0, ...},          // optional overrides, 0..3
 "badge_value": {"Tunnel Vision": 1.2, ...}, // optional overrides, 0..1.5
 "min_stats": {"SP": 85, "SD": 90},          // optional hard floors (stat >= value)
 "min_badges": {"Limitless Shooter": "Gold"},// optional hard floors (tier at least)
 "require_takeover": "Diesel" or null,
 "frame_filter": {"anomaly": ["Agility"], "body": ["Slim"], "height": [84, 87], "weight": [245, 270]}  // optional
}]}"""


# ----------------------------------------------------------------- state
class State:
    def __init__(self, pos: str, tag: str):
        self.pos = pos
        self.dir = STATE_DIR / tag
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "state.json"
        if self.path.exists():
            d = json.loads(self.path.read_text(encoding="utf-8"))
        else:
            d = {"round": 0, "pool": {}, "champions": [], "directives": [], "findings": [], "meta_history": []}
        self.d = d

    def save(self):
        self.path.write_text(json.dumps(self.d, indent=1), encoding="utf-8")

    @property
    def round(self):
        return self.d["round"]


def _cand_id(r: dict) -> str:
    key = json.dumps([r["frame"], r["stats"]], sort_keys=True)
    return hashlib.sha1(key.encode()).hexdigest()[:12]


ROLE_PROFILES: dict = {}


def role_profiles(pos: str) -> dict:
    """All shipped profiles for this position (role lenses for robustness)."""
    if pos not in ROLE_PROFILES:
        from ..meta import PROFILE_DIR
        ROLE_PROFILES[pos] = {p.stem: Profile.load(str(p)) for p in sorted(PROFILE_DIR.glob(f"{pos}_*.json"))}
    return ROLE_PROFILES[pos]


def _compact(r: dict, meta_p: Profile, prio_p: Profile) -> dict:
    st = [r["stats"][k] for k in sim.ATTRS]
    roles = {n: score(st, r["frame"]["pos"], p).total for n, p in role_profiles(r["frame"]["pos"]).items()}
    ms = score(st, r["frame"]["pos"], meta_p)
    ps = score(st, r["frame"]["pos"], prio_p)
    tier_abbr = {"Bronze": "B", "Silver": "S", "Gold": "G", "Diamond": "D", "Amethyst": "A"}
    return {
        "id": _cand_id(r), "frame": r["label"], "frame_key": r["frame"],
        "stats": r["stats"], "badge_points": r["badge_points"],
        "badges": {n: tier_abbr[t] for n, t in sorted(r["badges"].items(), key=lambda kv: -sim.TIER_COST[kv[1]])},
        "takeovers": [t for t in r["takeovers"] if t not in ("Unleash", "Resolve")],
        "meta_score": ms.total, "priority_score": ps.total, "role_scores": roles,
        "caps_source": r.get("caps_source", "measured"),
    }


# ----------------------------------------------------------------- experiments
def _clean_experiment(e: dict, meta_p: Profile, prio_p: Profile, round_no: int, idx: int) -> Profile | None:
    base = prio_p if str(e.get("base", "")).upper().startswith("PRI") else meta_p
    name = "".join(ch for ch in str(e.get("name", f"exp{idx}")) if ch.isalnum() or ch == "_")[:40] or f"exp{idx}"
    aw = {k: float(max(0, min(3, v))) for k, v in (e.get("attr_weight") or {}).items() if k in sim.IDX}
    bv = {k: float(max(0, min(1.5, v))) for k, v in (e.get("badge_value") or {}).items() if k in sim.BADGES}
    ms = {k: int(max(25, min(99, v))) for k, v in (e.get("min_stats") or {}).items() if k in sim.IDX}
    mb = {k: v for k, v in (e.get("min_badges") or {}).items() if k in sim.BADGES and v in sim.TIERS}
    rt = e.get("require_takeover")
    if rt not in [t["name"] for t in sim.TAKEOVERS if sim.takeover_allowed(t, base.pos)]:
        rt = None
    ff = {}
    fl = e.get("frame_filter") or {}
    pr = sim.position_rules(base.pos)
    if isinstance(fl.get("anomaly"), list):
        ff["anomaly"] = [a for a in fl["anomaly"] if a in pr["anomalies"]] or None
    if isinstance(fl.get("body"), list):
        ff["body"] = [b for b in fl["body"] if b in sim.BODY_TYPES] or None
    for k in ("height", "weight", "wingspan"):
        v = fl.get(k)
        if isinstance(v, list) and len(v) == 2 and all(isinstance(x, (int, float)) for x in v):
            ff[k] = [int(v[0]), int(v[1])]
    ff = {k: v for k, v in ff.items() if v}
    p = base.derive(f"r{round_no}_{idx}_{name}", attr_weight=aw, badge_value=bv)
    p.min_stats, p.min_badges, p.require_takeover, p.frame_filter = ms, mb, rt, ff
    p.description = str(e.get("hypothesis", ""))[:300]
    return p


def offline_experiments(meta_p: Profile, prio_p: Profile, n: int, rng: random.Random) -> list[dict]:
    """No-model explorer: random but sensible perturbations (used when no LLM is available)."""
    out = []
    pr = sim.position_rules(meta_p.pos)
    for i in range(n):
        e = {"name": f"rand{i}", "base": rng.choice(["META", "PRIORITY"]), "hypothesis": "random perturbation",
             "attr_weight": {k: round(rng.uniform(0.3, 2.5), 2) for k in rng.sample(sim.ATTRS, 4)}}
        if rng.random() < 0.5:
            e["frame_filter"] = {"anomaly": [rng.choice(pr["anomalies"])]}
        if rng.random() < 0.4:
            e["min_stats"] = {rng.choice(["SP", "SD", "3P"]): rng.choice([80, 85, 88, 90])}
        out.append(e)
    return out


# ----------------------------------------------------------------- the round
class Researcher:
    def __init__(self, pos: str = "C", meta: str = "C_meta", priority: str = "C_speed_dunk_shoot",
                 tag: str | None = None, explorers: int = 3, per_explorer: int = 4, top_per_exp: int = 12,
                 allow_derived: bool = False, log=print):
        self.pos = pos
        self.tag = tag or f"{pos}_{priority}"
        self.state = State(pos, self.tag)
        learned = self.state.dir / "meta_learned.json"
        self.meta = Profile.load(str(learned)) if learned.exists() else Profile.load(meta)
        self.priority = Profile.load(priority)
        self.explorers = explorers
        self.per_explorer = per_explorer
        self.top_per_exp = top_per_exp
        self.allow_derived = allow_derived
        self.log = log
        self.backend = llm.backend()
        self.brief = game_brief(pos)

    # -- helpers
    def _ask(self, tier, system, prompt, kind):
        t = time.time()
        rep = llm.ask(tier, system, prompt, max_tokens=6000)
        search.journal(self.state.round, kind, rep.model, "reply", {"text": rep.text, "secs": time.time() - t,
                                                                    "cost": rep.cost_usd})
        return llm.parse_json(rep.text)

    def _robust(self):
        pool = list(self.state.d["pool"].values())
        roles = sorted({k for c in pool for k in c.get("role_scores", {})})
        best = {k: max((c.get("role_scores", {}).get(k, 0) for c in pool), default=1) or 1 for k in roles}
        for c in pool:
            rs = c.get("role_scores", {})
            c["robust"] = round(100 * sum(rs.get(k, 0) / best[k] for k in roles) / max(1, len(roles)), 2)

    def leaderboard(self, key="meta_score", n=15):
        if key == "robust":
            self._robust()
        pool = list(self.state.d["pool"].values())
        return sorted(pool, key=lambda c: -c.get(key, 0))[:n]

    def _rescore_pool(self):
        for c in self.state.d["pool"].values():
            st = [c["stats"][k] for k in sim.ATTRS]
            c["meta_score"] = score(st, self.pos, self.meta).total
            c["priority_score"] = score(st, self.pos, self.priority).total

    def _context(self) -> str:
        lb = self.leaderboard("meta_score", 6)
        lp = self.leaderboard("priority_score", 6)
        lr = self.leaderboard("robust", 4)
        f = self.state.d["findings"][-12:]
        dirs = self.state.d["directives"]
        return json.dumps({"round": self.state.round, "top_by_meta": lb, "top_by_priority": lp, "top_by_robustness": lr,
                           "findings_so_far": f, "directives_from_opus": dirs}, separators=(",", ":"))

    # -- 1. explore
    def explore(self, rng: random.Random) -> list[Profile]:
        specs = []
        if self.backend == "offline":
            specs = offline_experiments(self.meta, self.priority, self.explorers * self.per_explorer, rng)
        else:
            sys_p = ("You are a fast build-space explorer for a basketball game optimizer. You propose experiments; "
                     "an exact solver then finds the best stat line for every frame under each experiment. "
                     "Be creative but grounded in the badge/takeover thresholds. JSON only.")
            angles = ["speed-first (SP/AC) while keeping standing dunk and shooting badges",
                      "standing dunk + Traffic Finisher/Diesel/Rim Rocker paths with shooting floors",
                      "shooting (Tunnel Vision, Limitless, Catch & Pop) with SP floors; test anomalies and bodies",
                      "two-way balance: defense badges (Intimidator, Rim Saver) without losing speed",
                      "frame regions nobody has tried yet (short/long wingspan, light/heavy weight, each anomaly)"]
            jobs = []
            with cf.ThreadPoolExecutor(max_workers=self.explorers) as ex:
                for i in range(self.explorers):
                    angle = angles[(self.state.round * self.explorers + i) % len(angles)]
                    prompt = (f"{self.brief}\nRESEARCH GOAL: strongest overall meta {self.pos} builds; priority: "
                              f"{self.priority.description}\nYOUR ANGLE: {angle}\nCURRENT STATE:\n{self._context()}\n\n"
                              f"Propose {self.per_explorer} experiments that could beat the current leaders or map "
                              f"an untested trade-off. Use exact badge thresholds for floors.\n{EXPERIMENT_SCHEMA}")
                    jobs.append(ex.submit(self._ask, "haiku", sys_p, prompt, f"haiku_explorer_{i}"))
                for j in jobs:
                    try:
                        specs += (j.result().get("experiments") or [])[: self.per_explorer]
                    except Exception as e:  # a bad reply must not kill the round
                        self.log(f"  explorer failed: {e}")
            if not specs:
                specs = offline_experiments(self.meta, self.priority, self.explorers * self.per_explorer, rng)
        profs = []
        for i, e in enumerate(specs):
            p = _clean_experiment(e, self.meta, self.priority, self.state.round, i)
            if p:
                profs.append(p)
        return profs

    # -- 2/3. evaluate
    def evaluate(self, profs: list[Profile]) -> list[dict]:
        new = []
        for p in profs:
            t = time.time()
            res = search.run(p, top=self.top_per_exp, allow_derived=self.allow_derived, round_no=self.state.round,
                             agent="engine", note=p.description)
            res = [r for r in res if r["feasible"]][: self.top_per_exp]
            for r in res:
                c = _compact(r, self.meta, self.priority)
                c["found_by"] = p.name
                old = self.state.d["pool"].get(c["id"])
                if old:
                    c["found_by"] = old["found_by"]
                self.state.d["pool"][c["id"]] = c
                new.append(c)
            best = res[0]["label"] if res else "-"
            self.log(f"  {p.name}: {len(res)} builds, best {res[0]['score'] if res else '-'} @ {best} ({time.time()-t:.0f}s)")
        # always keep the canonical profiles' own optimum in the pool
        return new

    # -- 4. analyze
    def analyze(self, new: list[dict]) -> dict:
        short = {c["id"]: c for c in self.leaderboard("meta_score", 10) + self.leaderboard("priority_score", 10)
                 + self.leaderboard("robust", 8)}
        short.update({c["id"]: c for c in sorted(new, key=lambda c: -c["meta_score"])[:6]})
        shortlist = list(short.values())
        if self.backend == "offline":
            return {"shortlist": [c["id"] for c in shortlist], "analysis": "offline: ranked by scores",
                    "archetypes": []}
        sys_p = ("You are a senior analyst for a basketball-game build optimizer. Compare candidate builds rigorously: "
                 "badge tiers actually reached, takeovers, speed/dunk/shooting numbers, what each sacrifices. "
                 "Point out builds that are strong only on paper (e.g. weak contest badges, no shooting badge "
                 "above Silver). JSON only.")
        prompt = (f"{self.brief}\nPRIORITY: {self.priority.description}\nCANDIDATES:\n"
                  f"{json.dumps(shortlist, separators=(',', ':'))}\n\nReturn ONLY JSON: {{\"archetypes\":[{{\"name\":...,"
                  "\"ids\":[...],\"profile\":\"what it is good/bad at\"}}],\"tradeoffs\":[\"...\"],"
                  "\"shortlist\":[{\"id\":...,\"why\":...}] (best 8, strongest first),"
                  "\"red_flags\":[{\"id\":...,\"issue\":...}],\"analysis\":\"<=150 words\"}")
        try:
            return self._ask("sonnet", sys_p, prompt, "sonnet_analyst")
        except Exception as e:
            self.log(f"  analyst failed: {e}")
            return {"shortlist": [{"id": c["id"]} for c in shortlist[:8]], "analysis": f"analyst failed: {e}"}

    # -- 5. direct
    def direct(self, analysis: dict) -> dict:
        ids = [s["id"] if isinstance(s, dict) else s for s in analysis.get("shortlist", [])]
        cands = [self.state.d["pool"][i] for i in ids if i in self.state.d["pool"]]
        if self.backend == "offline":
            return {"champions": [{"id": c["id"], "verdict": "top meta score"} for c in self.leaderboard()[:3]],
                    "directives": [], "meta_updates": {}, "converged": False, "findings": []}
        sys_p = ("You are the research director. You decide which builds are genuinely the strongest meta builds "
                 "(not just big single numbers), you keep the scoring model honest, and you steer the next round. "
                 "Change META weights only with a concrete reason from the evidence. JSON only.")
        prompt = (f"{self.brief}\nPRIORITY: {self.priority.description}\n"
                  f"CURRENT META MODEL: badge_value={json.dumps(self.meta.badge_value)} attr_weight="
                  f"{json.dumps(self.meta.attr_weight)} takeover_value={json.dumps(self.meta.takeover_value)} "
                  f"weights badge_w={self.meta.badge_w} points_w={self.meta.points_w} attr_w={self.meta.attr_w} "
                  f"takeover_w={self.meta.takeover_w}\n"
                  f"ANALYST REPORT: {json.dumps(analysis, separators=(',', ':'))}\nSHORTLIST: "
                  f"{json.dumps(cands, separators=(',', ':'))}\nHISTORY: {json.dumps(self.state.d['findings'][-15:])}\n\n"
                  "Return ONLY JSON: {\"champions\":[{\"id\":...,\"rank\":1,\"verdict\":\"why it is the strongest\"}] "
                  "(up to 5, must be ids from SHORTLIST),\"findings\":[\"durable lessons learned this round\"],"
                  "\"meta_updates\":{\"badge_value\":{...},\"attr_weight\":{...},\"takeover_value\":{...}} (only "
                  "changes, may be empty),\"directives\":[\"concrete instructions for next round's explorers\"],"
                  "\"converged\": true|false}")
        try:
            return self._ask("opus", sys_p, prompt, "opus_director")
        except Exception as e:
            self.log(f"  director failed: {e}")
            return {"champions": [{"id": c["id"], "verdict": "fallback: meta score"} for c in self.leaderboard()[:3]],
                    "directives": [], "meta_updates": {}, "converged": False, "findings": []}

    # -- learning: apply Opus' revisions to the META profile
    def learn(self, decision: dict):
        up = decision.get("meta_updates") or {}
        changed = {}
        for fld, lo, hi, keys in (("badge_value", 0, 1.5, sim.BADGES), ("attr_weight", 0, 3, sim.IDX),
                                  ("takeover_value", 0, 15, {t["name"] for t in sim.TAKEOVERS})):
            for k, v in (up.get(fld) or {}).items():
                if k in keys and isinstance(v, (int, float)):
                    getattr(self.meta, fld)[k] = float(max(lo, min(hi, v)))
                    changed.setdefault(fld, {})[k] = v
        if changed:
            self.meta.version += 1
            self.meta.save(self.state.dir / "meta_learned.json")
            self.state.d["meta_history"].append({"round": self.state.round, "changes": changed})
            self._rescore_pool()
        return changed

    def baseline(self):
        """Solve the canonical profiles themselves (round 0 anchor)."""
        self.log("baseline: canonical META and PRIORITY profiles over all frames")
        return self.evaluate([self.meta.derive(f"base_{self.meta.name}"),
                              self.priority.derive(f"base_{self.priority.name}")])

    def run_round(self, rng: random.Random) -> dict:
        r = self.state.round
        self.log(f"=== round {r}  (backend: {self.backend}) ===")
        if r == 0 and not self.state.d["pool"]:
            self.baseline()
        profs = self.explore(rng)
        self.log(f"explorers proposed {len(profs)} experiments")
        new = self.evaluate(profs)
        analysis = self.analyze(new)
        decision = self.direct(analysis)
        changed = self.learn(decision)
        champs = []
        for ch in decision.get("champions", []):
            c = self.state.d["pool"].get(ch.get("id"))
            if c:
                champs.append({**c, "verdict": ch.get("verdict", ""), "round": r})
        if champs:
            self.state.d["champions"] = champs
        self.state.d["findings"] += [f"r{r}: {x}" for x in decision.get("findings", [])]
        self.state.d["directives"] = decision.get("directives", [])
        self.state.d["last_analysis"] = analysis
        self.state.d["round"] = r + 1
        self.state.save()
        search.journal(r, "round", "-", "summary", {"experiments": [p.name for p in profs],
                                                    "champions": [c["id"] for c in champs],
                                                    "meta_changes": changed, "converged": decision.get("converged")})
        self.log(f"round {r} done: champions {[c['frame'] for c in champs][:3]}  meta changes: {bool(changed)}")
        return decision

    def run(self, rounds: int = 3, seed: int = 7, stop_when_converged: bool = True):
        rng = random.Random(seed)
        for _ in range(rounds):
            d = self.run_round(rng)
            if stop_when_converged and d.get("converged") and self.state.round >= 2:
                self.log("director reports convergence")
                break
        return self.state.d
