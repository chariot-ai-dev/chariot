"""What the tests of the chair's processes share: the supervisor, its processes, and a voice and an ear on their messages."""
import math
import os
import socket
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

from artheia.gen_server.probe import ArtheiaContext, wire
from artheia.gen_server.probe.codec import Codec
from artheia.gen_server.probe.pg import PgProbe

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "install/central/config"
failed = 0


def step(name, ok, detail=""):
    global failed
    failed += not ok
    print("%s  %-52s %s" % ("PASS" if ok else "FAIL", name, detail), flush=True)
    return ok


def finish():
    print("FAILED: %d" % failed if failed else "all steps passed", flush=True)
    sys.stdout.flush()
    os._exit(1 if failed else 0)


def ms():
    return int(time.monotonic() * 1000)


def wait(cond, timeout, period=0.01):
    """What cond() returned as soon as it is true, and the seconds until then."""
    t0 = time.monotonic()
    while True:
        v = cond()
        if v or time.monotonic() - t0 > timeout:
            return v, time.monotonic() - t0
        time.sleep(period)


def theia(*args):
    return subprocess.run(["theia", *args], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60)


def start():
    r = theia("start", "central", "-d", "--no-seed")
    if r.returncode:
        raise RuntimeError("theia start: " + r.stdout[-400:])


def process(name):
    """(pid, its parent's pid) of the program <name>, or (None, None). By its short name: where /proc/PID/exe of a supervisor with
    capabilities points, only root may see."""
    for d in os.listdir("/proc"):
        try:
            if d.isdigit() and open("/proc/%s/comm" % d).read().strip() == name:
                state, parent = open("/proc/%s/stat" % d).read().rsplit(")", 1)[1].split()[:2]
                if state != "Z":
                    return int(d), int(parent)
        except OSError:
            pass
    return None, None


class Ear:
    """Joins the groups of messages, keeps what comes, sends into groups, and calls nodes."""
    serial = 0

    def __init__(self, listen):
        Ear.serial += 1
        protos = {p: Codec(Path(os.environ[v]) / "proto") for p, v in (
            ("system.contracts", "CONTRACTS"), ("system.mavlink", "CONTRACTS"), ("system.signals", "CONTRACTS"), ("system.drive", "CONTRACTS"),
            ("system.camingest", "PERCEPTION"), ("system.meteor", "PERCEPTION"), ("system.rules", "INTENT"), ("system.planner", "MOTION"), ("system.wc", "MOTION"), ("system.guard", "MOTION"))}
        protos["system.chairworld"] = Codec(ROOT / "proto")
        self.cls = lambda package, message: protos[package]._message_class(package, package.replace(".", "_") + "_" + message)
        self.ctx = ArtheiaContext(str(ROOT / "system/wc/package.art"), proto_root=os.environ["MOTION"] + "/proto")
        self.probe = self.ctx.probe_external(0x7E57D07E, (os.getpid() & 0xFFFF) | (Ear.serial << 16), name="chair_test").start()
        # a context knows the nodes of one package: the connector needs its own
        self.connector = ArtheiaContext(str(ROOT / "system/vehicle/package.art"), proto_root=os.environ["CONTRACTS"] + "/proto")
        self.to_connector = self.connector.probe_external(0x7E57D07F, (os.getpid() & 0xFFFF) | (Ear.serial << 16), name="chair_test_2").start()
        self.pg = PgProbe(self.probe, node_name="chair_test-%d-%d" % (os.getpid(), Ear.serial))
        self.pg.start_keepalive()
        self.sock = socket.socket(socket.AF_TIPC, socket.SOCK_RDM)
        self.groups = {}
        self.got = {m: deque(maxlen=20000) for _, m in listen}       # message -> (when, message)
        for package, message in listen:
            self._join(package, message)

    def _join(self, package, message):
        name, cls = package.replace(".", "_") + "_" + message, self.cls(package, message)

        def on(fields):
            if fields.get("_service_id") == wire.service_id(name) and fields.get("_raw") is not None:
                m = cls()
                m.ParseFromString(fields["_raw"])
                self.got[message].append((time.monotonic(), m))
        if int(self.pg.join(name, on).get("status", 1)) != 0:
            raise RuntimeError("the supervisor refused " + name)

    def close(self):
        """Needed before the next supervisor: it gives out the same addresses again, and a socket left here would take a share
        of what is meant for others."""
        for f in (self.pg.shutdown, self.probe.stop, self.to_connector.stop, self.sock.close):
            try:
                f()
            except Exception:                        # noqa: BLE001  the supervisor is gone already
                pass

    def send(self, package, message, **fields):
        name = package.replace(".", "_") + "_" + message
        if name not in self.groups:
            self.groups[name] = int(self.pg._sup_join_call(name, join=False)["group_type"])
        pb = self.cls(package, message)(**fields).SerializeToString()
        hdr = wire.Header(msg_type=wire.MSG_GEN_CAST, proto_len=len(pb), service_id=wire.service_id(name), timestamp_ns=time.time_ns())
        try:
            self.sock.sendto(hdr.pack() + pb, (socket.TIPC_ADDR_NAMESEQ, self.groups[name], 0, 0xFFFFFFFF))
        except OSError:
            pass                                     # nobody is in the group at this moment

    def last(self, message, age=None):
        """The newest one; with `age` only if it is not older than that, in s."""
        q = self.got[message]
        return q[-1][1] if q and (age is None or time.monotonic() - q[-1][0] < age) else None

    def since(self, message, t0):
        return [(t, m) for t, m in list(self.got[message]) if t >= t0]

    def wait(self, message, cond, timeout):
        """The first one from now on for which cond holds, and the seconds until it came."""
        t0 = time.monotonic()
        hit, _ = wait(lambda: next(((t, m) for t, m in self.since(message, t0) if cond(m)), None), timeout, 0.005)
        return (hit[1], hit[0] - t0) if hit else (None, timeout)


def connect(listen, timeout=25):
    """An Ear, as soon as the supervisor answers."""
    t0 = time.monotonic()
    while True:
        try:
            return Ear(listen)
        except Exception:                            # noqa: BLE001
            if time.monotonic() - t0 > timeout:
                raise
            time.sleep(0.3)


class Driver:
    """Rules and planner in one, as simple as can be: straight ahead for so many metres, then stand. It looks at nothing: what
    stands in the way is the guard's. Ten permissions and ten plans a second, as long as it is not silent. go() is a person's start:
    a new generation, with which the guard engages. Before the first one the permission is to stand."""
    HZ, ACCEL, DECEL = 10, 0.5, 0.5

    def __init__(self, ear):
        self.ear, self.lock, self.silent = ear, threading.Lock(), False
        self.v = self.length = 0.0
        self.start, self.epoch, self.seq = None, None, 0
        self.generation = int(time.monotonic())
        threading.Thread(target=self._run, daemon=True).start()

    def go(self, v, length):
        with self.lock:
            self.v, self.length, self.start = v, length, None
            self.generation += 1

    def _run(self):
        while True:
            time.sleep(1 / self.HZ)
            pose = self.ear.last("PoseOdom", 0.2)
            with self.lock:
                if self.silent or not pose:
                    continue
                if self.start is None or self.epoch != pose.epoch:
                    self.start, self.epoch = (pose.x, pose.y, pose.heading), pose.epoch
                self._send(pose)

    def _send(self, pose):
        self.seq += 1
        x0, y0, h = self.start
        c, s = math.cos(h), math.sin(h)
        gone = (pose.x - x0) * c + (pose.y - y0) * s
        point = lambda t, d, v: dict(t=t, x=x0 + d * c, y=y0 + d * s, heading=h, v=v, w=0.0)      # noqa: E731
        now = time.monotonic_ns()
        self.ear.send("system.drive", "DrivePermit", seq=self.seq, t_ns=now, valid_ms=500, generation=self.generation, command=1 if self.length else 0,
                      reason=10 if self.length else 0, v_max=self.v, room=0.3, has_goal=True, goal_x=x0 + self.length * c, goal_y=y0 + self.length * s)
        way, stop, dt = [], [], 0.08
        d, v = gone, max(0.0, pose.v)
        for i in range(48):
            way.append(point(i * dt, d, v))
            v = max(0.0, min(v + self.ACCEL * dt, self.v, math.sqrt(2 * self.DECEL * max(0.0, self.length - d))))
            d = min(d + v * dt, max(self.length, gone))
        d, v, dt = gone, max(0.0, pose.v), 0.15
        for i in range(24):
            stop.append(point(i * dt, d, v))
            d, v = d + v * dt, max(0.0, v - self.DECEL * dt)
        stop[-1]["v"] = 0.0
        self.ear.send("system.drive", "DrivePlan", seq=self.seq, t_ns=pose.t_ns, epoch=pose.epoch, permit_seq=self.seq, generation=self.generation,
                      result=1, way=way, stop=stop)


class Feeds:
    """Messages sent again and again, by one thread."""

    def __init__(self, ear):
        self.ear, self.feeds, self.lock = ear, {}, threading.Lock()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        due = {}
        while True:
            with self.lock:
                feeds = dict(self.feeds)
            for name, (period, package, message, fields) in feeds.items():
                if time.monotonic() >= due.get(name, 0):
                    due[name] = time.monotonic() + period
                    stamp = {} if message == "EgoState" else {"ts_ms": ms()}
                    self.ear.send(package, message, **stamp, **fields)
            time.sleep(0.005)

    def set(self, name, period, package, message, **fields):
        with self.lock:
            self.feeds[name] = (period, package, message, fields)

    def stop(self, *names):
        with self.lock:
            for n in names:
                self.feeds.pop(n, None)


def signal_text(m):
    return "no state" if m is None else "left=%d right=%d stop=%d tail=%d back=%d sound=%d/%d outputs=%d why='%s'" % (
        m.left, m.right, m.stop, m.tail, m.back, m.sound, m.sound_seq, m.outputs, m.why)
