#!/usr/bin/env python3
"""The chair's processes under the Theia supervisor drive ArduRover's simulator, and each of them is killed on the way.

The test is the person, who asks WcArbiter to engage, and stands in for rules and planner with a straight way (stack.Driver), over TIPC.
It sends no drive command. The surroundings are the process `world`: an empty field, as map and tracks. Whether the vehicle
moves it reads from the simulator itself (the true position, not the estimate), over a second MAVLink link, so that it also knows
while nothing of the chair runs.
One line for each step, PASS or FAIL. Exit status 0: no step failed. run_chair.sh installs the rig `sim` and starts this.
"""
import json
import math
import os
import signal
import socket
import struct
import subprocess
import threading
import time
from pathlib import Path

import stack
from stack import process, step, wait

RUN = Path(os.environ["RUN"])
ARDUPILOT = Path(os.environ["ARDUPILOT"])
FIRMWARE = os.environ.get("SITL_CHAIR")              # the board sitl_chair: the firmware's motor bridge, brake and stick, its 300 ms, on simulated pins
BINARY = Path(FIRMWARE) if FIRMWARE else ARDUPILOT / "build/sitl/bin/ardurover"
ALL = ("vehicle", "guard", "signals", "world")
WC_MODE = ("MANUAL", "ENGAGING", "AUTO", "OVERRIDE", "ESTOP")
REQUEST = {"STATUS": 0, "ENGAGE": 1, "DISENGAGE": 2, "ESTOP": 3, "RELEASE": 4, "DISARM": 5}
HOLD, GUIDED = 4, 15
LAT, LON = 473977420, 85455940                       # where it starts, in 1e-7 degrees
UP = 2
LISTEN = [("system.mavlink", "MavState"), ("system.mavlink", "MavDriveCmd"), ("system.mavlink", "MavHealth"), ("system.mavlink", "MavEvent"),
          ("system.contracts", "EgoState"), ("system.wc", "WcModeState"), ("system.signals", "SignalState"),
          ("system.drive", "PoseOdom"), ("system.drive", "GroundMapHeader"), ("system.drive", "TrackSet"), ("system.guard", "GuardState"),
          ("system.chairworld", "WorldState")]
NO_FAULT, MAP_FAULT = 0, 2
SET_MODE, ARM, RELEASED = 1, 2, 2    # MavRequestKind, MavBrake
VIEW_AGE_STOP = 0.6              # s, chair/numbers.hh
VIEW_AGE_FRONT = 0.2             # s, the same file


class Simulator:
    """ArduRover with its chair model, and the second link to it."""

    def __init__(self):
        self.track, self.mode, self.armed, self.child = [], None, None, None     # track: (when, north, east, speed)
        self.motion = []                             # (when, speed ahead, turn to the left): signed, in m/s and rad/s
        self.link, self.lock, self.seq, self.switch = None, threading.Lock(), 0, 1000
        threading.Thread(target=self._read, daemon=True).start()
        if FIRMWARE:
            threading.Thread(target=self._radio, daemon=True).start()

    def start(self, params=None):
        d = ARDUPILOT / "Tools/autotest/default_params"
        params = params or [d / "rover.parm", d / "rover-skid.parm", Path(os.environ["VEHICLE"]) / "test/sitl/wc.parm",
                            Path(__file__).resolve().with_name("chair.parm")]
        if FIRMWARE:
            hal = ARDUPILOT / "libraries"
            params = [d / "rover.parm", d / "rover-skid.parm", hal / "AP_HAL_Zephyr/hwdef/beaglebone_ai64/defaults.parm",
                      hal / "AP_HAL_SITL/hwdef/sitl_chair/chair.parm"]
        cwd = RUN / "sitl"
        cwd.mkdir(exist_ok=True)
        for f in cwd.iterdir():
            if f.is_file():
                f.unlink()                           # no parameters or state of an earlier run
        self.child = subprocess.Popen(
            [BINARY, "-S", "--model", "chair", "--speedup", "1", "-I0",
             "--home", "47.397742,8.545594,488,90", "--defaults", ",".join(map(str, params))],
            cwd=cwd, stdout=open(RUN / "drive-sitl.log", "w"), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)

    def radio(self, release=1000):
        """The caregiver's radio as MAVLink overrides, sticks in the middle; `release`: the switch that opens the parking brake."""
        p = struct.pack("<8H2B", 1500, 65535, 1500, 65535, 65535, 65535, release, 65535, 1, 1)      # 65535: left alone
        self.seq = (self.seq + 1) % 256
        head = bytes([len(p), 0, 0, self.seq, 255, 190, 70, 0, 0])
        with self.lock:
            if self.link:
                try:
                    self.link.sendall(b"\xfd" + head + p + struct.pack("<H", self.crc(head + p + bytes([124]))))
                except OSError:
                    pass

    def _radio(self):
        while True:
            self.radio(self.switch)
            time.sleep(0.1)

    @staticmethod
    def crc(data):
        crc = 0xFFFF
        for b in data:
            t = (b ^ crc) & 0xFF
            t = (t ^ (t << 4)) & 0xFF
            crc = ((crc >> 8) ^ (t << 8) ^ (t << 3) ^ (t >> 4)) & 0xFFFF
        return crc

    def _ask(self, s):
        """SIM_STATE 20 times a second on this link (COMMAND_LONG, MAV_CMD_SET_MESSAGE_INTERVAL)."""
        payload = struct.pack("<7fHBBB", 108, 50000, 0, 0, 0, 0, 0, 511, 1, 1, 0)
        head = bytes([len(payload), 0, 0, 0, 254, 190, 76, 0, 0])
        s.sendall(b"\xfd" + head + payload + struct.pack("<H", self.crc(head + payload + bytes([152]))))

    def _read(self):
        while True:
            try:
                with socket.create_connection(("127.0.0.1", 5762), timeout=2) as s:
                    buf, asked, self.link = b"", 0, s
                    while True:
                        if time.monotonic() - asked > 2:
                            self._ask(s)
                            asked = time.monotonic()
                        more = s.recv(4096)
                        if not more:
                            break
                        buf = self._frames(buf + more)
            except OSError:
                time.sleep(0.2)

    def _frames(self, buf):
        while True:
            at = buf.find(b"\xfd")
            if at < 0:
                return b""
            buf = buf[at:]
            if len(buf) < 12 or len(buf) < 12 + buf[1]:
                return buf
            n, msg = buf[1], int.from_bytes(buf[7:10], "little")
            # of the controller alone: it passes the connector's heartbeat on
            extra = {0: 50, 108: 32}.get(msg) if (buf[5], buf[6]) == (1, 1) else None
            if extra is not None:
                if self.crc(buf[1:10 + n] + bytes([extra])) != int.from_bytes(buf[10 + n:12 + n], "little"):
                    buf = buf[1:]
                    continue
                p = buf[10:10 + n].ljust(96, b"\0")
                if msg == 0:
                    self.mode, self.armed = struct.unpack("<I", p[:4])[0], bool(p[6] & 128)
                else:
                    vn, ve = struct.unpack_from("<2f", p, 72)
                    yaw, turn = struct.unpack_from("<f", p, 24)[0], struct.unpack_from("<f", p, 48)[0]
                    self.motion.append((time.monotonic(), vn * math.cos(yaw) + ve * math.sin(yaw), -turn))
                    lat, lon = struct.unpack_from("<2i", p, 84)
                    self.track.append((time.monotonic(), (lat - LAT) * 0.0111319, (lon - LON) * 0.0111319 * math.cos(math.radians(LAT / 1e7)),
                                       math.hypot(vn, ve)))
            buf = buf[12 + n:]

    def speed(self):
        return self.track[-1][3] if self.track and time.monotonic() - self.track[-1][0] < 0.5 else float("nan")

    def way(self, t0, t1=None):
        """How far it has come since t0, along its way, in m. A step below 3 cm is not counted: the position is rounded to one."""
        pts = [(x, y) for t, x, y, v in self.track if t >= t0 and (t1 is None or t <= t1)]
        total, at = 0.0, None
        for p in pts:
            if at is None or math.dist(at, p) > 0.03:
                total += math.dist(at, p) if at else 0
                at = p
        return total

    def far(self, t0):
        pts = [p for p in self.track if p[0] >= t0]
        return round(math.dist(pts[0][1:3], pts[-1][1:3]), 2)

    def stands(self, timeout):
        """Seconds until it stands (below 3 cm/s for half a second), or None."""
        ok, s = wait(lambda: len(self.track) > 10 and time.monotonic() - self.track[-1][0] < 0.3 and
                     all(v < 0.03 for t, _, _, v in self.track[-10:]), timeout)
        return s if ok else None


class Person:
    """The stack as the person uses it. A new one after every start of the supervisor."""

    def __init__(self, driver=True):
        self.ear = stack.connect(LISTEN)
        self.driver = stack.Driver(self.ear) if driver else None

    def call(self, node, what, **args):
        probe, ctx = (self.ear.to_connector, self.ear.connector) if node == "MavCtrl" else (self.ear.probe, self.ear.ctx)
        for again in (True, False):
            try:
                return probe.call(ctx.ref(node), what, timeout=3.0, **args)
            except OSError:                          # the connection to a process that has been killed since
                if not again:
                    raise
                probe.reset_clients()

    def ask(self, kind):
        return self.call("WcArbiter", "Request", kind=REQUEST[kind], source="test")

    def path(self, length, v=1.0):
        self.driver.go(v, length)

    def guard(self):
        return self.ear.last("GuardState", 0.3)

    def mode(self):
        m = self.ear.last("WcModeState", 1.5)
        return WC_MODE[m.mode] if m else None

    def why(self):
        m = self.ear.last("WcModeState")
        return m.reason if m else ""

    def up(self, timeout=40):
        """The link is up, the position is known, the arbiter speaks, the map is there."""
        def ready():
            h, st = self.ear.last("MavHealth", 1.5), self.ear.last("MavState", 1)
            return h and h.link == UP and st and st.ekf_position_ok and self.ear.last("EgoState", 0.5) and self.mode() and self.ear.last("GroundMapHeader", 0.3)
        return wait(ready, timeout)

    def release(self, sim):
        """What a person does before each drive, if the controller is the chair's firmware: armed, in HOLD, sticks in the middle, the switch
        for a second; then the controller wants 2 s without another mode request."""
        if not FIRMWARE or self.brake() == RELEASED and sim.mode == HOLD and sim.armed:
            return True
        ask = lambda kind, **how: self.call("MavCtrl", "Request", kind=kind, source="person", **how)      # noqa: E731
        if self.mode() in ("AUTO", "ENGAGING"):
            self.ask("DISENGAGE")
            wait(lambda: self.mode() == "MANUAL", 3)
        if sim.mode != HOLD:
            ask(SET_MODE, mode=HOLD)
        wait(lambda: sim.mode == HOLD and sim.speed() < 0.03, 8)
        t0 = time.monotonic()
        while not sim.armed and time.monotonic() - t0 < 30:
            ask(ARM)
            wait(lambda: sim.armed, 2)
        for _ in range(4):
            time.sleep(0.7)
            sim.switch = 2000
            time.sleep(1)
            sim.switch = 1000
            if wait(lambda: self.brake() == RELEASED, 1)[0]:
                time.sleep(2.3)
                return True
        print("      the parking brake did not open: mode %s, armed %s, brake %s" % (sim.mode, sim.armed, self.brake()), flush=True)
        return False

    def brake(self):
        m = self.ear.last("MavState", 1.5)
        return m.parking_brake if m else None

    def drive(self, sim, v=1.0, length=60.0, faster_than=0.8):
        """A person's start along a straight path, until it is at speed. False with the reason printed when that fails."""
        self.release(sim)
        self.path(length, v)
        ok, _ = wait(lambda: self.mode() == "AUTO" and sim.speed() > faster_than, 40)
        if not ok:
            print("      not at speed: mode %s (%s), rover mode %s, armed %s, %.2f m/s" % (
                self.mode(), self.why(), sim.mode, sim.armed, sim.speed()), flush=True)
            line(self, sim, 41)
        return bool(ok)


def line(me, sim, seconds):
    """What guard, arbiter and chair did in the last seconds, a line for each change."""
    t0, was = time.monotonic() - seconds, None
    modes = me.ear.since("WcModeState", t0 - 1)
    for t, g in me.ear.since("GuardState", t0):
        mode = next((WC_MODE[m.mode] + " " + m.reason for w, m in reversed(modes) if w <= t), "?")
        now = (g.fault, g.hand_over, g.self_driving, g.on_way, round(g.share, 1), round(g.v_max, 1), g.asked, mode)
        if now != was:
            v = next((v for w, _, _, v in reversed(sim.track) if w <= t), 0)
            print("        %6.2f s  fault %s over %d self %d way %d share %.1f max %.1f asked %d; %s; %.2f m/s" % ((t - t0 - seconds,) + now[:-1] + (mode, v)), flush=True)
            was = now
    late(me, t0)


def late(me, t0):
    """When the map at hand was older than the guard bears at full speed (view_age_front), and how old: a few of these are enough, for the guard stays slow until all were young for a while."""
    maps = [(w, m.t_ns * 1e-9) for w, m in me.ear.since("GroundMapHeader", t0)]
    old = [(b[0] - t0, b[0] - a[1]) for a, b in zip(maps, maps[1:]) if b[0] - a[1] > VIEW_AGE_FRONT]
    ages = sorted(b[0] - a[1] for a, b in zip(maps, maps[1:]))
    print("        %d maps; the oldest at hand, half %.0f ms, most %.0f ms; older than %.0f ms %d times%s" % (
        len(maps), 1000 * ages[len(ages) // 2] if ages else -1, 1000 * ages[-1] if ages else -1, 1000 * VIEW_AGE_FRONT, len(old),
        ": " + ", ".join("%.1f s %.0f ms" % (t, 1000 * g) for t, g in old[:12]) if old else ""), flush=True)


def ages(me, t0, name):
    """Every map and pose since t0, with all their times, and the guard's: what was late, where, and whether by a constant. In RUN/NAME.csv, in ms after t0."""
    ms = lambda ns: "%.1f" % ((ns * 1e-9 - t0) * 1e3) if ns else "0"
    with open(RUN / (name + ".csv"), "w") as f:
        print("arrived,what,seq,stamp,sent,oldest_view,newest_view,pose_at_hand,fault,clock_error", file=f)
        pose, rows = None, [(w, "pose", m) for w, m in me.ear.since("PoseOdom", t0)] + [(w, "map", m) for w, m in me.ear.since("GroundMapHeader", t0)] \
            + [(w, "tracks", m) for w, m in me.ear.since("TrackSet", t0)] + [(w, "guard", m) for w, m in me.ear.since("GuardState", t0)]
        for w, what, m in sorted(rows, key=lambda r: r[0]):
            pose = m if what == "pose" else pose
            views = [v.t_ns for v in m.views] if what == "map" else []
            print(ms(w * 1e9), what, getattr(m, "seq", ""), ms(m.t_ns), ms(m.pub_ns) if hasattr(m, "pub_ns") else "", ms(min(views)) if views else "", ms(max(views)) if views else "",
                  ms(pose.t_ns) if pose else "", m.fault if what == "guard" else "", "%.1f" % m.clock_err_ms if what == "pose" else "", sep=",", file=f)


def kill(name):
    pid = process(name)[0]
    t = time.monotonic()
    os.kill(pid, signal.SIGKILL)
    return pid, t


def restarted(name, old, timeout=15):
    new, s = wait(lambda: process(name)[0] not in (None, old) and process(name)[0], timeout)
    return new, s


def quiet(sim, seconds=8):
    """It does not move for so long."""
    t = time.monotonic()
    time.sleep(seconds)
    far, fast = sim.way(t), max(v for w, _, _, v in sim.track if w >= t)
    if far < 0.06 and fast < 0.05:
        return True
    print("      it moved %.2f m, up to %.2f m/s" % (far, fast), flush=True)
    return False


def delays(**late):
    """start_delay_ms for the nodes of a process (a parameter that every generated main knows)."""
    nodes = {"vehicle": ("mav_ctrl", "mav_link"), "guard": ("chair_guard", "wc_arbiter"), "signals": ("signals",), "world": ("world",)}
    for p in ALL:
        f = stack.CONFIG / (p + ".json")
        d = json.loads(f.read_text())
        for i, n in enumerate(nodes[p]):
            d["nodes"].setdefault(n, {})["start_delay_ms"] = late.get(p, 0) if i == 0 else 0
        f.write_text(json.dumps(d, indent=2))


def main():
    sim = Simulator()

    # ---- the stack first, the controller later
    stack.start()
    me = Person()
    ok, s = wait(lambda: all(process(p)[0] for p in ALL) and me.mode(), 20)
    sup = process("supervisor")[0]
    step("four processes, each a child of the supervisor", ok and all(process(p)[1] == sup for p in ALL),
         ", ".join("%s %s" % (p, process(p)[0]) for p in ALL))
    r = me.ask("ENGAGE")
    step("without a controller: engage is refused", not r.get("ok") and me.mode() == "MANUAL", r.get("reason"))
    sim.start()
    ok, s = me.up(120)
    step("the controller comes later: link up, position known", ok, "after %.1f s" % s)
    time.sleep(2)
    m = me.ear.last("SignalState", 1)
    step("lamps dark, not armed", m and not (m.left or m.right or m.stop), stack.signal_text(m))

    # ---- a path
    t0 = time.monotonic()
    step("plans, and the permission to stand: nothing moves", quiet(sim, 3) and not sim.armed)
    me.release(sim)
    me.path(6.0)
    t0 = time.monotonic()
    ok, s = wait(lambda: me.mode() == "AUTO", 40)
    step("a new permission to go: the guard engages; armed, GUIDED, AUTO", ok and sim.armed and sim.mode == GUIDED, "after %.1f s" % s)
    wait(lambda: sim.speed() > 0.5, 10)
    done = sim.stands(20)
    st = me.ear.last("WcModeState")
    step("drives 6 m and stops at the end", done is not None and abs(sim.way(t0) - 6.0) < 0.4, "%.2f m, %s m from the start; %s" % (
        sim.way(t0), sim.far(t0), me.mode()))
    step("stop lamp before it stands, and while it does",
         any(m.stop and "slows" in m.why for _, m in me.ear.since("SignalState", t0)) and me.ear.last("SignalState").stop,
         stack.signal_text(me.ear.last("SignalState")))
    with open(RUN / "drive-stop.csv", "w") as f:     # the last 4 s of that way: what was asked, estimated and true
        print("t_s,cmd_v,cmd_w,estimate_v,true_v", file=f)
        now, cmds, ego = time.monotonic(), me.ear.since("MavDriveCmd", t0), me.ear.since("EgoState", t0)
        for t, v, _ in list(sim.motion):             # signed: backward is negative
            if t > now - 4:
                c, e = next((m for w, m in reversed(cmds) if w <= t), None), next((m for w, m in reversed(ego) if w <= t), None)
                print("%.3f,%s,%s,%s,%.3f" % (t - now, "%.3f" % c.v if c else "", "%.3f" % c.omega if c else "", "%.3f" % e.speed if e else "", v), file=f)
    if me.ear.last("SignalState").back:
        print("        backing light: see drive-stop.csv", flush=True)

    # ---- what it drives by goes silent: the guard stops it, and nobody else
    step("the guard sees pose, map and tracks", me.guard() and me.guard().fault == NO_FAULT and me.ear.last("TrackSet", 0.3))
    step("drives again", me.drive(sim))
    t = time.monotonic()
    me.driver.silent = True
    still = sim.stands(8)
    ended, _ = wait(lambda: me.mode() == "MANUAL", 3)
    step("rules and planner silent: stands, and the guard ends the self-driving", still is not None and ended, "after %.2f s, %.2f m on" % (still or -1, sim.way(t)))
    me.driver.silent = False
    step("they speak again, no new start: it stays where it is", quiet(sim, 4) and me.mode() == "MANUAL")
    step("a new start: drives", me.drive(sim))
    old, t = kill("world")
    new, s = restarted("world", old)
    time.sleep(1.5)
    headers = [w for w, _ in me.ear.since("GroundMapHeader", t - 0.5)]
    gap = max((b - a for a, b in zip(headers, headers[1:])), default=-1)
    slow = min(v for w, _, _, v in sim.track if w >= t)
    step("the map's process killed, and back at once: a gap shorter than the guard bears, the drive goes on",
         new and 0 < gap < VIEW_AGE_STOP and slow > 0.5 and me.mode() == "AUTO", "no map for %.2f s, slowest %.2f m/s" % (gap, slow))
    f = stack.CONFIG / "world.json"
    full = f.read_text()
    d = json.loads(full)
    d["nodes"]["chair_world"]["empty_ms"] = 4000       # a parameter goes by the node's name, start_delay_ms by the process's
    f.write_text(json.dumps(d, indent=2))
    old, t = kill("world")
    new, s = restarted("world", old)
    still = sim.stands(3.4 - s)
    early = sim.speed()
    step("the map's process back at once with an empty map: nothing is free, it stands",
         new and still is not None and early < 0.03, "process back after %.2f s; stands after %.2f s, %.2f m on; guard: fault %s, share %.2f" % (
             s, time.monotonic() - t, sim.way(t), me.guard().fault, me.guard().share))
    f.write_text(full)
    went, s = wait(lambda: sim.speed() > 0.8, 15)
    print("      the map is full again: %s" % ("it goes on by itself after %.1f s" % s if went else "it stays where it is"), flush=True)
    step("drives again", went or me.ask("DISENGAGE") and me.drive(sim))
    around = time.monotonic() - 3
    delays(world=6000)                               # the guard bears 4 s without a map from the moment it says so
    old, t = kill("world")
    bad, s = wait(lambda: me.guard() and me.guard().fault == MAP_FAULT, 3)
    still = sim.stands(3.5)
    step("the map's process killed, and away for 6 s: the guard says so and stands", bad and still is not None, "fault after %.2f s; stands after %.2f s, %.2f m on" % (
        s, time.monotonic() - t, sim.way(t)))
    new, _ = restarted("world", old)
    back, _ = wait(lambda: me.ear.last("GroundMapHeader", 0.2), 10)
    delays()
    step("the map comes back: it waits for a person", new and back and quiet(sim, 3), "guard: fault %s, hand over %s" % (me.guard().fault, me.guard().hand_over))
    me.ask("DISENGAGE")
    time.sleep(1)

    # ---- the driving process is killed
    step("drives again", me.drive(sim))
    time.sleep(2)
    ages(me, around, "drive-map-ages")
    old, t = kill("guard")
    new, s = restarted("guard", old)
    hold, h = wait(lambda: sim.mode == HOLD, 5)
    still = sim.stands(8)
    step("guard killed: the connector ends the drive (rule 1)", hold and still is not None,
         "HOLD %.2f s, stands %.2f s after the kill, %.2f m on; new pid %s" % (h + s, time.monotonic() - t, sim.way(t), new))
    step("it does not go on by itself", new and quiet(sim) and me.mode() == "MANUAL" and sim.mode == HOLD, "mode %s, rover mode %s" % (me.mode(), sim.mode))
    step("a new start: drives", me.drive(sim))

    # ---- the connector is killed
    old, t = kill("vehicle")
    es, e = wait(lambda: me.mode() == "ESTOP", 5)
    still = sim.stands(8)
    new, _ = restarted("vehicle", old)
    off, d = wait(lambda: sim.armed is False and sim.mode == HOLD, 15)
    step("vehicle killed: stands, e-stop, disarmed", es and still is not None and off,
         "arbiter ESTOP after %.2f s (%s); stands after %.2f s, %.2f m on; new pid %s" % (e, me.why(), still or -1, sim.way(t), new))
    ok, _ = me.up()
    step("it does not go on by itself", ok and quiet(sim) and not sim.armed, "mode %s, armed %s" % (me.mode(), sim.armed))
    r = me.ask("ENGAGE")
    step("engage is refused until a person releases", not r.get("ok"), r.get("reason"))
    me.ask("RELEASE")
    wait(lambda: me.mode() == "MANUAL" and me.ear.last("MavHealth", 1) and me.ear.last("MavHealth").drive == 0, 5)
    step("released and engaged: drives", me.drive(sim))

    # ---- the lamps are killed
    others = [process(p)[0] for p in ("vehicle", "guard")]
    t = time.monotonic()
    old, _ = kill("signals")
    new, s = restarted("signals", old)
    time.sleep(3)
    slow = min(v for w, _, _, v in sim.track if w >= t)
    step("signals killed: the drive goes on", new and slow > 0.8 and me.mode() == "AUTO" and me.ear.last("SignalState", 0.5),
         "slowest %.2f m/s; signals %s -> %s" % (slow, old, new))
    for _ in range(4):                               # again and again: the supervisor gives up on it, and on it alone
        pid, _ = wait(lambda: process("signals")[0], 1)
        if not pid:
            break
        os.kill(pid, signal.SIGKILL)
        wait(lambda: process("signals")[0] != pid, 2)
        time.sleep(0.2)
    gone = not wait(lambda: process("signals")[0], 4)[0]
    t = time.monotonic()
    time.sleep(2)
    step("signals dies again and again: given up, nothing else ends",
         gone and [process(p)[0] for p in ("vehicle", "guard")] == others and me.mode() == "AUTO" and sim.speed() > 0.8, "%.2f m/s" % sim.speed())
    if sim.speed() < 0.8:
        line(me, sim, 25)

    # ---- the supervisor is stopped, then killed, while it drives
    for how in ("stopped", "killed"):
        t = time.monotonic()
        if how == "stopped":
            stack.theia("stop")
        else:
            os.kill(process("supervisor")[0], signal.SIGKILL)
        still = sim.stands(15)
        left = [p for p in ALL if process(p)[0]]
        # stopped: the connector's last word is HOLD. Killed: nobody says anything, and the controller waits for 3 s
        step("supervisor %s while it drives: stands" % how,
             still is not None and (how == "killed" or not left and sim.mode == HOLD and sim.way(t) < 1.5),
             "after %.2f s, %.2f m on; rover mode %s, armed %s; still running: %s" % (
                 time.monotonic() - t, sim.way(t), sim.mode, sim.armed, ", ".join(left) or "none"))
        for p in left:
            os.kill(process(p)[0], signal.SIGKILL)   # as systemd does with what is left of a service
        me.ear.close()
        step("without the stack it stays where it is", quiet(sim, 5))
        # ---- the order of starts: each time another process comes 4 s late
        delays(**({"vehicle": 4000} if how == "stopped" else {"guard": 4000}))
        stack.start()
        me = Person()
        ok, s = me.up()
        step("started again (%s late): up, and it does not move" % ("vehicle" if how == "stopped" else "guard"),
             ok and quiet(sim, 5) and me.mode() == "MANUAL", "up after %.1f s; rover mode %s, armed %s" % (s, sim.mode, sim.armed))
        if how == "killed":
            r = me.ask("ENGAGE")
            if FIRMWARE:                             # it went to HOLD by itself and closed the brake: only a person's hand opens that
                step("armed in HOLD, its brake closed: engage moves nothing", quiet(sim, 4) and me.mode() != "AUTO" and me.brake() != RELEASED,
                     "%s; mode %s (%s), rover mode %s, brake %s" % (r.get("reason"), me.mode(), me.why(), sim.mode, me.brake()))
            else:
                step("still armed in GUIDED: engage is refused", not r.get("ok") and quiet(sim, 2), r.get("reason"))
            # Nobody of the stack owns this mode, so DISENGAGE changes nothing either. A person disarms (or takes the joystick).
            me.ask("DISARM")
            ok, _ = wait(lambda: sim.armed is False and me.ear.last("MavState", 1) and not me.ear.last("MavState").armed, 5)
            step("a person disarms it", ok, "rover mode %s" % sim.mode)
        step("engaged: drives", me.drive(sim))
    r = me.ask("DISENGAGE")
    step("disengage: answered, stands in HOLD", r.get("ok") and sim.stands(8) is not None and sim.mode == HOLD)
    delays()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:                               # noqa: BLE001
        step("no exception", False, repr(e))
    subprocess.run(["pkill", "-x", "ardurover"])
    stack.finish()
