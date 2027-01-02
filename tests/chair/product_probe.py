#!/usr/bin/env python3
"""The chair's own rules, planner and guard as processes, against ArduRover's simulator, in drawn worlds (the process `world`: truth as map
and tracks, nothing was seen by a camera). This script is the person: it opens the parking brake with the radio's switch, wishes to go
somewhere, says yes when asked, and says go again when the chair gave itself over. The world itself counts what must never happen.
One line for each step, PASS or FAIL. Exit status 0: no step failed. run_chair.sh installs the rig `sim` and starts this.
"""
import json
import math
import os
import re
import subprocess
import time
from collections import Counter
from pathlib import Path

import drive_probe
import stack
from drive_probe import RUN, WC_MODE, Person, Simulator
from stack import process, step, wait

DRIVEN = ("vehicle", "guard", "drive", "world", "signals")
COMMAND = ("stop", "go", "slow", "creep", "wait", "yield", "detour", "back_up", "follow", "park", "hand_over")
REASON = ("none", "person", "group", "thing", "road", "crossing", "unknown_ground", "no_room", "step", "traffic", "goal", "asked", "fault", "brake", "no_stick", "no_pose", "no_map", "no_tracks")
GO, GOAL, YES = 1, 3, 5                              # WishKind
WORLDS = [w.split(":") for w in os.environ.get("WORLDS", "sidewalk:0:1:90 with:0.1:1:150").split()]     # name, people per m2, seed, seconds at most
drive_probe.LISTEN += [("system.drive", "DrivePermit"), ("system.drive", "DrivePlan"), ("system.rules", "RulesState"), ("system.planner", "PlannerState")]


def used(name):
    """Resident memory in MB, and the seconds of CPU so far."""
    pid = process(name)[0]
    rss = next(int(line.split()[1]) for line in open("/proc/%d/status" % pid) if line.startswith("VmRSS"))
    t = open("/proc/%d/stat" % pid).read().rsplit(")", 1)[1].split()
    return rss / 1024, (int(t[11]) + int(t[12])) / os.sysconf("SC_CLK_TCK")


class Passenger:
    def __init__(self, me, sim):
        self.me, self.sim, self.seq, self.leg, self.said, self.gave, self.starts = me, sim, int(time.monotonic()), None, 0, 0, 0

    def say(self, kind, **where):
        self.seq += 1
        self.said = time.monotonic()
        self.me.ear.send("system.drive", "Wish", seq=self.seq, t_ns=time.monotonic_ns(), valid_ms=2000, source=1, kind=kind, **where)

    def step(self):
        w, p, now = self.me.ear.last("WorldState", 1), self.me.ear.last("DrivePermit", 0.5), time.monotonic()
        if not w or not w.anchored or not p or now - self.said < 1:
            return
        self.gave = (self.gave or now) if p.command == COMMAND.index("hand_over") else 0
        where = dict(x=w.goal_x, y=w.goal_y)
        if self.leg != w.leg or not p.has_goal and not self.gave and now - self.said > 3:
            self.leg = w.leg
            self.say(GOAL, **where)
        elif p.command == COMMAND.index("wait") and p.reason == REASON.index("asked"):
            self.say(YES)
        elif self.gave and now - self.gave > 1:
            self.starts += 1
            self.me.release(self.sim)
            self.say(GO)


def record(me, sim, t0, name):
    """One line for each step of the guard: how old was what it knew (by the stamps, and only what had come here by then), what was asked,
    estimated and true. And from that: how long the chair takes to do what it is told."""
    heard = {m: me.ear.since(m, t0 - 1) for m in ("PoseOdom", "GroundMapHeader", "TrackSet", "DrivePermit", "DrivePlan", "MavDriveCmd", "EgoState")}
    at, rows = {m: 0 for m in heard}, []
    true = [(t, v) for t, v, _ in list(sim.motion) if t >= t0 - 1]      # signed: backward is negative
    j = 0
    for _, g in me.ear.since("GuardState", t0):
        t, new = g.t_ns * 1e-9, {}
        for m, q in heard.items():
            while at[m] + 1 < len(q) and q[at[m] + 1][0] <= t:
                at[m] += 1
            new[m] = q[at[m]][1] if q and q[at[m]][0] <= t else None
        while j + 1 < len(true) and true[j + 1][0] <= t:
            j += 1
        age = ["%.0f" % ((g.t_ns - new[m].t_ns) * 1e-6) if new[m] else "" for m in ("PoseOdom", "GroundMapHeader", "TrackSet", "DrivePermit", "DrivePlan")]
        c, e, p = new["MavDriveCmd"], new["EgoState"], new["DrivePermit"]
        rows.append((t - t0, age, p.v_max if p else 0, g.share, g.fault, c.v if c else 0, c.omega if c else 0, e.speed if e else 0, true[j][1] if true else 0))
    with open(RUN / ("product-%s-steps.csv" % name), "w") as f:
        print("t_s,pose_ms,map_ms,tracks_ms,permit_ms,plan_ms,permit_v,share,fault,cmd_v,cmd_w,estimate_v,true_v", file=f)
        for t, age, *rest in rows:
            print("%.3f,%s,%s" % (t, ",".join(age), ",".join("%.3f" % x for x in rest)), file=f)
    for i, m in enumerate(("pose", "map", "tracks", "permit", "plan")):
        a = sorted(float(r[1][i]) for r in rows if r[1][i])
        if a:
            print("        age at the guard's step, %-6s ms: half %.0f, 95%% %.0f, most %.0f" % (m, a[len(a) // 2], a[len(a) * 95 // 100], a[-1]), flush=True)
    gaps = sorted(b[0] - a[0] for a, b in zip(rows, rows[1:]))
    print("        between two steps of the guard, ms: half %.0f, most %.0f" % (1000 * gaps[len(gaps) // 2], 1000 * gaps[-1]), flush=True)
    # the shift in time that makes the true speed most like the asked one; and how far it is above what was asked
    best = min(range(0, 31), key=lambda k: sum((rows[i][5] - rows[i + k][8]) ** 2 for i in range(len(rows) - 31)))
    print("        the true speed follows the asked one after %d ms" % (1000 * best * gaps[len(gaps) // 2]), flush=True)


HULL = {k: float(re.search(r"constexpr double hull_%s\s*=\s*([-\d.]+)" % k, Path(os.environ["CONTRACTS"], "include/chair/numbers.hh").read_text())[1]) for k in ("front", "rear", "side")}


def off_hull(x, y):
    """From the chair's outline to a point in its own frame, in m."""
    return math.hypot(max(x - HULL["front"], -HULL["rear"] - x, 0), max(abs(y) - HULL["side"], 0))


def approaches(sim, t0):
    """The world moves the chair by its own estimate. That one may creep by some cm/s while the chair stands, and then the world counts an
    approach that nobody would see. So once more with the simulator's true motion: does that, for itself, take the outline nearer to the
    person who is nearest, at under 0.10 m and by more than 1 cm/s? Returns the smallest gap of each time it did, and of each that only the
    estimate did."""
    true = [m for m in list(sim.motion) if m[0] >= t0 - 1]
    last, each, j = -1, [], 0
    for line in open(stack.ROOT / "install/central/supervisor.log", errors="replace"):
        m = re.search(r"near ([\d.]+) s  gap (-?[\d.]+) .* ahead (-?[\d.]+) left (-?[\d.]+)  own approach (\d)", line)
        if not m or float(m[1]) < t0 or float(m[2]) >= 0.10:
            continue
        t, gap, x, y = (float(m[k]) for k in (1, 2, 3, 4))
        while j + 1 < len(true) and true[j + 1][0] <= t:
            j += 1
        _, v, w = true[j]
        nearer = (off_hull(x, y) - off_hull(x - (v - w * y) * 0.01, y - w * x * 0.01)) / 0.01 > 0.01
        if nearer or m[5] == "1":
            if t - last > 0.1:
                each.append([False, 9.0])
            last = t
            each[-1] = [each[-1][0] or nearer, min(each[-1][1], gap)]
    return [g for own, g in each if own], [g for own, g in each if not own]


def drive(sim, name, density, seed, limit):
    f = stack.CONFIG / "world.json"
    d = json.loads(f.read_text())
    d["nodes"]["chair_world"].update(world=name, density=float(density), seed=int(seed))
    f.write_text(json.dumps(d, indent=2))
    title = name if float(density) == 0 else "%s, %s people per m2, seed %s" % (name, density, seed)
    stack.start()
    me = Person(driver=False)
    ok, s = me.up(120)
    step("%s: up" % title, ok and all(process(p)[0] for p in DRIVEN) and me.ear.last("DrivePermit", 0.5) and me.ear.last("DrivePlan", 0.5), "after %.1f s" % s)
    time.sleep(2)
    me.release(sim)
    t0, was, rider = time.monotonic(), {p: used(p) for p in DRIVEN}, Passenger(me, sim)
    files = name if float(density) == 0 else "%s-%s-%s" % (name, density, seed)
    log = open(RUN / ("product-%s.txt" % files), "w")
    seen, count, done = None, Counter(), False
    while time.monotonic() - t0 < float(limit) and not done:
        rider.step()
        p, w, g, r, l = (me.ear.last(m) for m in ("DrivePermit", "WorldState", "GuardState", "RulesState", "PlannerState"))
        if p:
            count[COMMAND[p.command] + "/" + REASON[p.reason]] += 1
            now = (COMMAND[p.command], REASON[p.reason], me.mode(), p.generation, g.fault if g else None, round(g.share, 1) if g else None, l.why if l else None, w.leg)
            if now != seen:
                seen = now
                print("%7.2f s  %-9s %-14s %.2f m/s  gen %d | %s | guard fault %s share %.2f | planner why %s | %.2f m/s at %.1f %.1f | nearest %.2f | %s" % (
                    time.monotonic() - t0, now[0], now[1], p.v_max, p.generation, now[2], now[4], g.share if g else -1, now[6], sim.speed(), w.x, w.y, w.nearest, r.fired if r else ""), file=log, flush=True)
        done = w.arrived
        time.sleep(0.05)
    took = time.monotonic() - t0
    w = me.ear.last("WorldState")
    step("%s: arrives" % title, done, "after %.1f s, %.1f m driven; %d starts again; %s (%s)" % (took, sim.way(t0), rider.starts, WC_MODE[me.ear.last("WcModeState").mode], me.why()))
    own, creeps = approaches(sim, t0)
    step("%s: nothing happened that never may" % title, not own and w.broken == 0, "nearest %.2f m; own approaches %s, others %d %s" % (w.least, own or 0, w.broken, w.what if w.broken else ""))
    if creeps:
        print("        NOT counted: %d times the estimate came nearer while the chair stood: gaps %s m" % (len(creeps), creeps), flush=True)
    step("%s: the rules never had to begin anew" % title, me.ear.last("RulesState").faults == 0)
    print("        commands: %s" % ", ".join("%s %d%%" % (k, 100 * n / sum(count.values())) for k, n in count.most_common(8)), flush=True)
    record(me, sim, t0, files)
    for p in DRIVEN:
        mb, cpu = used(p)
        print("        %-8s %4.0f MB, %4.1f %% of a core" % (p, mb, 100 * (cpu - was[p][1]) / took), flush=True)
    stack.theia("stop")
    me.ear.close()
    time.sleep(2)


def main():
    sim = Simulator()
    sim.start()
    for w in WORLDS:
        drive(sim, *w)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:                           # noqa: BLE001
        step("no exception", False, repr(e))
    subprocess.run(["pkill", "-x", "ardurover"])
    stack.finish()
