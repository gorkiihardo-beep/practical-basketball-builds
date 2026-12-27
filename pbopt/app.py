"""Desktop replica of the in-game Build Creator (Player Profile + Player Upgrade screens).

Same rules as the game: arrows clamp height/weight, wingspan stays within height..height+5,
body type and anomaly cycle, attribute arrows move linked attributes and stop when the
bar is full.  'Optimize' fills the frame with the best build for a profile.
"""
from __future__ import annotations

import threading
import tkinter as tk
from tkinter import ttk

from . import caps as capsmod
from . import sim
from .meta import PROFILE_DIR, Profile

BG, PANEL, FG, DIM = "#15171c", "#1f232b", "#e8e8e8", "#8a8f99"
CAT_COLORS = {"Finishing": "#3fa7ff", "Shooting": "#43d17a", "Playmaking": "#ffb020", "Defense": "#ff5a5a",
              "Physicals": "#d65cff"}
TIER_COLORS = {"Bronze": "#c07a3a", "Silver": "#c9cdd6", "Gold": "#f2c94c", "Diamond": "#6fd3ff",
               "Amethyst": "#b57bff"}


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("Practical Basketball - Build Creator (replica)")
        root.configure(bg=BG)
        self.frame = self._default_frame("C")
        self.stats = [25] * sim.N
        self.caps = None
        self._build_ui()
        self.refresh(reset=True)

    # ------------------------------------------------------------- frame logic (mirrors the game)
    def _default_frame(self, pos):
        h, ws, w = sim.position_rules(pos)["default"]
        return sim.Frame(pos, h, ws, w, "Normal", "None")

    def step(self, field, d):
        f = self.frame
        pr = sim.position_rules(f.pos)
        if field == "pos":
            i = (sim.POSITIONS.index(f.pos) + d) % len(sim.POSITIONS)
            self.frame = self._default_frame(sim.POSITIONS[i])
        elif field == "height":
            h = max(pr["height"][0], min(pr["height"][1], f.height + d))
            ws = max(h + pr["wingspanOverHeight"][0], min(h + pr["wingspanOverHeight"][1], f.wingspan))
            self.frame = sim.Frame(f.pos, h, ws, f.weight, f.body, f.anomaly)
        elif field == "wingspan":
            ws = max(f.height + pr["wingspanOverHeight"][0], min(f.height + pr["wingspanOverHeight"][1], f.wingspan + d))
            self.frame = sim.Frame(f.pos, f.height, ws, f.weight, f.body, f.anomaly)
        elif field == "weight":
            w = max(pr["weight"][0], min(pr["weight"][1], f.weight + 5 * d))
            self.frame = sim.Frame(f.pos, f.height, f.wingspan, w, f.body, f.anomaly)
        elif field == "anomaly":
            lst = pr["anomalies"]
            self.frame = sim.Frame(f.pos, f.height, f.wingspan, f.weight, f.body, lst[(lst.index(f.anomaly) + d) % len(lst)])
        elif field == "body":
            lst = sim.BODY_TYPES
            self.frame = sim.Frame(f.pos, f.height, f.wingspan, f.weight, lst[(lst.index(f.body) + d) % len(lst)], f.anomaly)
        self.refresh(reset=True)

    def attr_step(self, i, d):
        if not self.caps:
            return
        self.stats = sim.set_attribute(self.stats, self.caps, self.frame.pos, i, self.stats[i] + d)
        self.refresh()

    # ------------------------------------------------------------- UI
    def _build_ui(self):
        st = ttk.Style()
        st.theme_use("clam")
        st.configure("TCombobox", fieldbackground=PANEL, background=PANEL, foreground=FG)
        left = tk.Frame(self.root, bg=BG)
        left.grid(row=0, column=0, sticky="n", padx=10, pady=10)
        tk.Label(left, text="PLAYER PROFILE", bg=BG, fg=FG, font=("Segoe UI", 14, "bold")).pack(anchor="w")
        self.prof_vars = {}
        for field, label in (("pos", "POSITION"), ("height", "HEIGHT"), ("wingspan", "WING SPAN"),
                             ("weight", "WEIGHT"), ("anomaly", "ANOMALY"), ("body", "BODY TYPE")):
            tk.Label(left, text=label, bg=BG, fg=DIM, font=("Segoe UI", 8)).pack(anchor="w", pady=(6, 0))
            row = tk.Frame(left, bg=PANEL)
            row.pack(fill="x")
            v = tk.StringVar()
            self.prof_vars[field] = v
            tk.Label(row, textvariable=v, bg=PANEL, fg=FG, width=18, anchor="w",
                     font=("Segoe UI", 13)).pack(side="left", padx=8, pady=4)
            tk.Button(row, text="<", command=lambda f=field: self.step(f, -1), bg=PANEL, fg=FG, bd=0,
                      font=("Segoe UI", 12, "bold")).pack(side="left")
            tk.Button(row, text=">", command=lambda f=field: self.step(f, 1), bg=PANEL, fg=FG, bd=0,
                      font=("Segoe UI", 12, "bold")).pack(side="left", padx=(0, 6))
        self.src_var = tk.StringVar()
        tk.Label(left, textvariable=self.src_var, bg=BG, fg=DIM, wraplength=280, justify="left").pack(anchor="w", pady=8)

        opt = tk.Frame(left, bg=BG)
        opt.pack(anchor="w", pady=6, fill="x")
        tk.Label(opt, text="Optimize with profile", bg=BG, fg=DIM).pack(anchor="w")
        names = sorted(p.stem for p in PROFILE_DIR.glob("*.json"))
        self.prof_choice = ttk.Combobox(opt, values=names, state="readonly", width=26)
        self.prof_choice.set("C_meta" if "C_meta" in names else (names[0] if names else ""))
        self.prof_choice.pack(anchor="w")
        bt = tk.Frame(opt, bg=BG)
        bt.pack(anchor="w", pady=4)
        tk.Button(bt, text="Optimize frame", command=self.optimize, bg="#1f8f4e", fg="white", bd=0,
                  padx=8, pady=3).pack(side="left")
        tk.Button(bt, text="Reset", command=lambda: self.refresh(reset=True), bg="#8f1f2a", fg="white", bd=0,
                  padx=8, pady=3).pack(side="left", padx=6)
        tk.Button(bt, text="Fill bar", command=self.fill, bg="#2b4f8f", fg="white", bd=0,
                  padx=8, pady=3).pack(side="left")
        self.status = tk.StringVar()
        tk.Label(left, textvariable=self.status, bg=BG, fg="#f2c94c", wraplength=280, justify="left").pack(anchor="w")

        mid = tk.Frame(self.root, bg=BG)
        mid.grid(row=0, column=1, sticky="n", padx=6, pady=10)
        tk.Label(mid, text="PLAYER UPGRADE", bg=BG, fg=FG, font=("Segoe UI", 14, "bold")).grid(row=0, column=0,
                                                                                              columnspan=2, sticky="w")
        self.attr_vars, self.cap_vars = [], []
        cats = ["Finishing", "Shooting", "Playmaking", "Defense", "Physicals"]
        for ci, cat in enumerate(cats):
            box = tk.Frame(mid, bg=PANEL, padx=8, pady=6)
            box.grid(row=1 + ci // 2, column=ci % 2, sticky="nw", padx=4, pady=4)
            tk.Label(box, text=cat.upper(), bg=PANEL, fg=CAT_COLORS[cat], font=("Segoe UI", 11, "bold")).pack(anchor="w")
            for k in [k for k in sim.ATTRS if sim.CATEGORY[k] == cat]:
                i = sim.IDX[k]
                r = tk.Frame(box, bg=PANEL)
                r.pack(fill="x")
                tk.Label(r, text=sim.NAMES[k], bg=PANEL, fg=FG, width=17, anchor="w").pack(side="left")
                tk.Button(r, text="<<", command=lambda i=i: self.attr_step(i, -10), bg=PANEL, fg=DIM, bd=0).pack(side="left")
                tk.Button(r, text="<", command=lambda i=i: self.attr_step(i, -1), bg=PANEL, fg=FG, bd=0).pack(side="left")
                v = tk.StringVar()
                self.attr_vars.append((i, v))
                tk.Label(r, textvariable=v, bg=PANEL, fg=FG, width=3, font=("Segoe UI", 11, "bold")).pack(side="left")
                tk.Button(r, text=">", command=lambda i=i: self.attr_step(i, 1), bg=PANEL, fg=FG, bd=0).pack(side="left")
                tk.Button(r, text=">>", command=lambda i=i: self.attr_step(i, 10), bg=PANEL, fg=DIM, bd=0).pack(side="left")
                cv = tk.StringVar()
                self.cap_vars.append((i, cv))
                tk.Label(r, textvariable=cv, bg=PANEL, fg=DIM, width=3).pack(side="left", padx=(4, 0))
        self.attr_vars.sort()
        self.cap_vars.sort()
        barf = tk.Frame(mid, bg=BG)
        barf.grid(row=4, column=0, columnspan=2, sticky="we", pady=6)
        self.bar_canvas = tk.Canvas(barf, width=560, height=16, bg="#2a2e36", highlightthickness=0)
        self.bar_canvas.pack(side="left")
        self.bar_var = tk.StringVar()
        tk.Label(barf, textvariable=self.bar_var, bg=BG, fg=FG, font=("Segoe UI", 11, "bold")).pack(side="left", padx=8)

        right = tk.Frame(self.root, bg=BG)
        right.grid(row=0, column=2, sticky="n", padx=10, pady=10)
        tk.Label(right, text="BADGES", bg=BG, fg=FG, font=("Segoe UI", 14, "bold")).pack(anchor="w")
        self.bp_var = tk.StringVar()
        tk.Label(right, textvariable=self.bp_var, bg=BG, fg=DIM).pack(anchor="w")
        self.badge_box = tk.Text(right, width=38, height=30, bg=PANEL, fg=FG, bd=0, font=("Segoe UI", 9))
        self.badge_box.pack()
        for t, c in TIER_COLORS.items():
            self.badge_box.tag_configure(t, foreground=c)
        self.badge_box.tag_configure("h", foreground=DIM)

    # ------------------------------------------------------------- refresh
    def refresh(self, reset=False):
        f = self.frame
        self.prof_vars["pos"].set(sim.POSITION_NAMES[f.pos].upper())
        self.prof_vars["height"].set(sim.fmt_height(f.height))
        self.prof_vars["wingspan"].set(sim.fmt_height(f.wingspan))
        self.prof_vars["weight"].set(str(f.weight))
        self.prof_vars["anomaly"].set(f.anomaly.upper())
        self.prof_vars["body"].set(f.body.upper())
        caps, src = capsmod.get(f)
        self.caps = caps
        self.src_var.set({"measured": "Caps: measured in game (exact).",
                          "derived": "Caps: derived from measured body/anomaly deltas (not yet measured).",
                          "missing": "Caps: not measured for this frame yet."}[src])
        if reset or not caps:
            self.stats = [25] * sim.N
        if caps:
            self.stats = [min(s, c) for s, c in zip(self.stats, caps)]
        for i, v in self.attr_vars:
            v.set(str(self.stats[i]))
        for i, v in self.cap_vars:
            v.set(str(caps[i]) if caps else "?")
        self.bar_canvas.delete("all")
        if caps:
            bs = sim.bar_status(self.stats, caps, f.pos)
            w = int(560 * min(1, bs.score / 99))
            self.bar_canvas.create_rectangle(0, 0, w, 16, fill="#f2c94c" if bs.maxed else "#6aa0ff", width=0)
            self.bar_var.set("BUILD MAXED OUT" if bs.maxed else f"{bs.display} / 99")
        else:
            self.bar_var.set("-")
        rep = sim.badges(self.stats, f.pos)
        self.bp_var.set(f"Badge points: {rep.badge_points}   (cost {rep.total_cost} x {sim.position_rules(f.pos)['badgeMultiplier']})")
        self.badge_box.delete("1.0", "end")
        for cat in ("Finishing", "Shooting", "Playmaking", "Defense"):
            self.badge_box.insert("end", f"{cat.upper()}\n", "h")
            for n, t in sorted(rep.unlocked.items(), key=lambda kv: -sim.TIER_COST[kv[1]]):
                if sim.badge_category(n) == cat:
                    self.badge_box.insert("end", f"  {t:9s} {n}\n", t)
        self.badge_box.insert("end", "\nTAKEOVERS\n", "h")
        for t in sim.takeovers(self.stats, f.pos):
            self.badge_box.insert("end", f"  {t}\n")

    def fill(self):
        if self.caps:
            self.stats = sim.fill_bar(self.stats, self.caps, self.frame.pos)
            self.refresh()

    def optimize(self):
        if not self.caps:
            self.status.set("No caps for this frame.")
            return
        name = self.prof_choice.get()
        self.status.set(f"Optimizing with {name}...")

        def work():
            from .optimize import solve_frame
            prof = Profile.load(name)
            if prof.pos != self.frame.pos:
                prof = prof.derive(prof.name)
            r = solve_frame(self.frame, self.caps, prof)
            def done():
                if r.stats:
                    self.stats = r.stats
                    self.status.set(f"{name}: score {r.score}  BP {r.badge_points}  {r.status}")
                else:
                    self.status.set(f"{name}: {r.status}")
                self.refresh()
            self.root.after(0, done)
        threading.Thread(target=work, daemon=True).start()


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
