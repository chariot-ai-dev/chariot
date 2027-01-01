#!/usr/bin/env python3
"""The chair's processes under the Theia supervisor drive ArduRover's simulator, and each of them is killed on the way.

The test is the person: it asks WcTraj for a path and WcArbiter to engage, over TIPC. It sends no drive command. Whether the vehicle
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
ALL = ("vehicle", "motion", "signals")
WC_MODE = ("MANUAL", "ENGAGING", "AUTO", "OVERRIDE", "ESTOP")
REQUEST = {"STATUS": 0, "ENGAGE": 1, "DISENGAGE": 2, "ESTOP": 3, "RELEASE": 4, "DISARM": 5}
HOLD, GUIDED = 4, 15
LAT, LON = 473977420, 85455940                       # where it starts, in 1e-7 degrees
UP = 2
LISTEN = [("system.mavlink", "MavState"), ("system.mavlink", "MavHealth"), ("system.mavlink", "MavEvent"),
          ("system.contracts", "EgoState"), ("system.wc", "WcModeState"), ("system.signals", "SignalState")]


class Simulator:
    """ArduRover with its chair model, and the second link to it."""

    def __init__(self):
        self.track, self.mode, self.armed, self.child = [], None, None, None     # track: (when, north, east, speed)
        threading.Thread(target=self._read, daemon=True).start()

    def start(self):
        d = ARDUPILOT / "Tools/autotest/default_params"
        params = [d / "rover.parm", d / "rover-skid.parm", Path(os.environ["VEHICLE"]) / "test/sitl/wc.parm",
                  Path(__file__).resolve().with_name("chair.parm")]
        cwd = RUN / "sitl"
        cwd.mkdir(exist_ok=True)
        for f in cwd.iterdir():
            if f.is_file():
                f.unlink()                           # no parameters or state of an earlier run
        self.child = subprocess.Popen(
            [ARDUPILOT / "build/sitl/bin/ardurover", "-S", "--model", "chair", "--speedup", "1", "-I0",
             "--home", "47.397742,8.545594,488,90", "--defaults", ",".join(map(str, params))],
            cwd=cwd, stdout=open(RUN / "drive-sitl.log", "w"), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)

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
                    buf, asked = b"", 0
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

    def __init__(self):
        self.ear = stack.connect(LISTEN)

    def call(self, node, what, **args):
        for again in (True, False):
            try:
                return self.ear.probe.call(self.ear.ctx.ref(node), what, timeout=3.0, **args)
            except OSError:                          # the connection to a process that has been killed since
                if not again:
                    raise
                self.ear.probe.reset_clients()

    def ask(self, kind):
        return self.call("WcArbiter", "Request", kind=REQUEST[kind], source="test")

    def path(self, profile, **how):
        return self.call("WcTraj", "Start", profile=profile, **how)

    def mode(self):
        m = self.ear.last("WcModeState", 1.5)
        return WC_MODE[m.mode] if m else None

    def why(self):
        m = self.ear.last("WcModeState")
        return m.reason if m else ""

    def up(self, timeout=40):
        """The link is up, the position is known, the arbiter speaks."""
        def ready():
            h, st = self.ear.last("MavHealth", 1.5), self.ear.last("MavState", 1)
            return h and h.link == UP and st and st.ekf_position_ok and self.ear.last("EgoState", 0.5) and self.mode()
        return wait(ready, timeout)

    def drive(self, sim, v=1.0, length=60.0, faster_than=0.8):
        """A straight path, engage, until it is at speed. False with the reason printed when that fails."""
        self.path("straight", v_cruise=v, length=length)
        r = self.ask("ENGAGE")
        ok, _ = wait(lambda: self.mode() == "AUTO" and sim.speed() > faster_than, 40)
        if not ok:
            print("      engage: %s; mode %s (%s), rover mode %s, armed %s, %.2f m/s" % (
                r, self.mode(), self.why(), sim.mode, sim.armed, sim.speed()), flush=True)
        return bool(ok)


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
    nodes = {"vehicle": ("mav_ctrl", "mav_link"), "motion": ("wc_traj", "wc_ctrl", "wc_arbiter"), "signals": ("signals",)}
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
    step("three processes, each a child of the supervisor", ok and all(process(p)[1] == sup for p in ALL),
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
    me.path("straight", v_cruise=1.0, length=6.0)
    step("a path alone moves nothing", quiet(sim, 3) and not sim.armed)
    me.path("straight", v_cruise=1.0, length=6.0)
    t0 = time.monotonic()
    me.ask("ENGAGE")
    ok, s = wait(lambda: me.mode() == "AUTO", 40)
    step("engage: armed, GUIDED, AUTO", ok and sim.armed and sim.mode == GUIDED, "after %.1f s" % s)
    wait(lambda: sim.speed() > 0.5, 10)
    done = sim.stands(20)
    st = me.ear.last("WcModeState")
    step("drives 6 m and stops at the end", done is not None and abs(sim.way(t0) - 6.0) < 0.4, "%.2f m, %s m from the start; %s" % (
        sim.way(t0), sim.far(t0), me.mode()))
    step("stop lamp before it stands, and while it does",
         any(m.stop and "slows" in m.why for _, m in me.ear.since("SignalState", t0)) and me.ear.last("SignalState").stop,
         stack.signal_text(me.ear.last("SignalState")))

    # ---- the driving process is killed
    step("drives again", me.drive(sim))
    old, t = kill("motion")
    new, s = restarted("motion", old)
    hold, h = wait(lambda: sim.mode == HOLD, 5)
    still = sim.stands(8)
    step("motion killed: the connector ends the drive (rule 1)", hold and still is not None,
         "HOLD %.2f s, stands %.2f s after the kill, %.2f m on; new pid %s" % (h + s, time.monotonic() - t, sim.way(t), new))
    step("it does not go on by itself", new and quiet(sim) and me.mode() == "MANUAL" and sim.mode == HOLD, "mode %s, rover mode %s" % (me.mode(), sim.mode))
    step("a new path and a new engage: drives", me.drive(sim))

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
    others = [process(p)[0] for p in ("vehicle", "motion")]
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
         gone and [process(p)[0] for p in ("vehicle", "motion")] == others and me.mode() == "AUTO" and sim.speed() > 0.8, "%.2f m/s" % sim.speed())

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
        delays(**({"vehicle": 4000} if how == "stopped" else {"motion": 4000}))
        stack.start()
        me = Person()
        ok, s = me.up()
        step("started again (%s late): up, and it does not move" % ("vehicle" if how == "stopped" else "motion"),
             ok and quiet(sim, 5) and me.mode() == "MANUAL", "up after %.1f s; rover mode %s, armed %s" % (s, sim.mode, sim.armed))
        if how == "killed":
            r = me.ask("ENGAGE")
            step("still armed in GUIDED: engage is refused", not r.get("ok") and quiet(sim, 2), r.get("reason"))
            # Nobody of the stack owns this mode, so DISENGAGE changes nothing either. A person disarms (or takes the joystick).
            me.ask("DISARM")
            ok, _ = wait(lambda: sim.armed is False and me.ear.last("MavState", 1) and not me.ear.last("MavState").armed, 5)
            step("a person disarms it", ok, "rover mode %s" % sim.mode)
        step("engaged: drives", me.drive(sim))
    me.ask("DISENGAGE")
    step("disengage: stands in HOLD", sim.stands(8) is not None and sim.mode == HOLD)
    delays()


try:
    main()
except Exception as e:                               # noqa: BLE001
    step("no exception", False, repr(e))
subprocess.run(["pkill", "-x", "ardurover"])
stack.finish()
