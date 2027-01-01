#!/usr/bin/env python3
"""The signal service as others see it: over TIPC, while the Theia supervisor runs it. run_signals.sh starts both.

The probe is the sources of SignalRequest and the connector (MavState, MavHealth, EgoState), and it listens to SignalState.
One line for each step, PASS or FAIL. Exit status 0: no step failed.
"""
import os
import signal
import socket
import sys
import threading
import time
from pathlib import Path

from artheia.gen_server.probe import ArtheiaContext, wire
from artheia.gen_server.probe.pg import PgProbe

ROOT = Path(__file__).resolve().parents[2]
PERSON, DRIVE = 1, 2
LEFT, RIGHT = 1, 2
HORN = 2
LINK_UP = 2


def ms():
    return int(time.monotonic() * 1000)


class Probe:
    def __init__(self):
        self.ctx = ArtheiaContext(str(ROOT / "system/vehicle/package.art"), proto_root=os.environ["CONTRACTS"] + "/proto")
        self.probe = self.ctx.probe_external(0x7E57D07E, (os.getpid() & 0xFFFF) | 0x10000, name="signals_probe").start()
        self.pg = PgProbe(self.probe, node_name="signals_probe-%d" % os.getpid())
        self.pg.start_keepalive()
        self.states = []                # (when, SignalState)
        self.sock = socket.socket(socket.AF_TIPC, socket.SOCK_RDM)
        self.groups = {}
        cls = self.cls("system.signals", "SignalState")
        name = "system_signals_SignalState"

        def got(fields):
            if fields.get("_service_id") == wire.service_id(name) and fields.get("_raw") is not None:
                m = cls()
                m.ParseFromString(fields["_raw"])
                self.states.append((time.monotonic(), m))
        if int(self.pg.join(name, got).get("status", 1)) != 0:
            raise RuntimeError("the supervisor refused the group")
        self.feeds = {}                 # name -> (period, what to send); sent by one thread
        self.lock = threading.Lock()
        threading.Thread(target=self._feed, daemon=True).start()

    def cls(self, package, message):
        return self.ctx.codec._message_class(package, package.replace(".", "_") + "_" + message)

    def send(self, package, message, **fields):
        name = package.replace(".", "_") + "_" + message
        if name not in self.groups:
            rep = self.pg._sup_join_call(name, join=False)
            self.groups[name] = int(rep["group_type"])
        pb = self.cls(package, message)(**fields).SerializeToString()
        hdr = wire.Header(msg_type=wire.MSG_GEN_CAST, proto_len=len(pb), service_id=wire.service_id(name), timestamp_ns=time.time_ns())
        self.sock.sendto(hdr.pack() + pb, (socket.TIPC_ADDR_NAMESEQ, self.groups[name], 0, 0xFFFFFFFF))

    def _feed(self):
        due = {}
        while True:
            with self.lock:
                feeds = dict(self.feeds)
            for name, (period, package, message, fields) in feeds.items():
                if time.monotonic() >= due.get(name, 0):
                    due[name] = time.monotonic() + period
                    stamp = {} if message == "EgoState" else {"ts_ms": ms()}
                    self.send(package, message, **stamp, **fields)
            time.sleep(0.005)

    def feed(self, name, period, package, message, **fields):
        with self.lock:
            self.feeds[name] = (period, package, message, fields)

    def stop(self, *names):
        with self.lock:
            for n in names:
                self.feeds.pop(n, None)

    def source(self, source, **fields):
        self.feed("source%d" % source, 0.3, "system.signals", "SignalRequest", source=source, **fields)

    def since(self, t0):
        return [(t, m) for t, m in list(self.states) if t >= t0]

    def wait(self, cond, timeout):
        """The first state from now on for which cond holds, and the seconds until it came."""
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            for t, m in self.since(t0):
                if cond(m):
                    return m, t - t0
            time.sleep(0.005)
        return None, timeout


failed = 0


def step(name, ok, detail=""):
    global failed
    failed += not ok
    print("%s  %-44s %s" % ("PASS" if ok else "FAIL", name, detail), flush=True)


def text(m):
    return "no state" if m is None else "left=%d right=%d stop=%d tail=%d back=%d sound=%d/%d outputs=%d why='%s'" % (
        m.left, m.right, m.stop, m.tail, m.back, m.sound, m.sound_seq, m.outputs, m.why)


def service():
    """(pid, its parent's pid) of the service, from /proc."""
    for d in os.listdir("/proc"):
        try:
            if d.isdigit() and os.readlink("/proc/%s/exe" % d).endswith("/bin/signals"):
                return int(d), int(open("/proc/%s/stat" % d).read().rsplit(")", 1)[1].split()[1])
        except OSError:
            pass
    return None, None


def main():
    for _ in range(40):
        try:
            p = Probe()
            break
        except Exception as e:                       # noqa: BLE001  the supervisor answers a moment after its start
            error = e
            time.sleep(0.5)
    else:
        step("the supervisor answers", False, repr(error))
        return

    m, _ = p.wait(lambda m: True, 10)
    pid, parent = service()
    parent_name = open("/proc/%d/comm" % parent).read().strip() if parent else None
    step("the supervisor runs the service", m is not None and parent_name == "supervisor", "pid %s, parent %s" % (pid, parent_name))
    t0 = time.monotonic()
    time.sleep(3)
    got = p.since(t0)
    step("SignalState at 10 Hz, dark", 27 <= len(got) <= 32 and not any(m.left or m.right or m.stop or m.tail or m.sound or m.why
         for _, m in got), "%d in 3 s; %s" % (len(got), text(got[-1][1] if got else None)))

    p.source(PERSON, turn=LEFT, light=2, horn_seq=4)
    m, s = p.wait(lambda m: m.left, 2)
    step("a person wants left, and the tail light", m is not None and not m.right and m.tail and m.period_ms == 667 and
         m.on_ms == 333 and m.outputs == 0 and m.why == "left person", "after %.0f ms: %s" % (s * 1e3, text(m)))
    step("the answer comes at once", s < 0.08, "%.0f ms" % (s * 1e3))
    p.source(DRIVE, turn=RIGHT)
    m, _ = p.wait(lambda m: m.right, 1.5)
    step("the chair's wish does not win", m is None, text(m))
    p.source(PERSON, turn=LEFT, light=2, horn_seq=5)
    t0 = time.monotonic()
    m, _ = p.wait(lambda m: m.sound == HORN, 2)
    time.sleep(2)
    step("one press, one horn", m is not None and len({m.sound_seq for _, m in p.since(t0) if m.sound == HORN}) == 1, text(m))

    p.stop("source%d" % PERSON, "source%d" % DRIVE)
    m, s = p.wait(lambda m: not (m.left or m.right), 6)
    step("the sources fall silent: blinkers off", m is not None and s < 3.1, "after %.2f s (valid for 1 s, then whole blinks)" % s)

    p.feed("state", 0.1, "system.mavlink", "MavState", link=LINK_UP, armed=True)
    p.feed("health", 0.5, "system.mavlink", "MavHealth", link=LINK_UP)
    p.feed("ego", 0.04, "system.contracts", "EgoState", speed=0.0)
    m, _ = p.wait(lambda m: m.stop, 2)
    time.sleep(1.5)
    last = p.states[-1][1]
    step("armed and standing: stop lamp", m is not None and last.stop and not last.left, text(last))
    p.stop("ego")
    m, s = p.wait(lambda m: m.left and m.right, 3)
    step("no EgoState while armed: both blink", m is not None and m.why == "both no motion" and 0.8 < s < 1.3, "after %.2f s: %s" % (s, text(m)))
    p.feed("ego", 0.04, "system.contracts", "EgoState", speed=0.0)
    m, _ = p.wait(lambda m: not m.left, 4)
    p.stop("state", "health", "ego")
    m, s = p.wait(lambda m: m.left and m.right, 3)
    step("the connector falls silent: both blink", m is not None and "link lost" in m.why, "after %.2f s: %s" % (s, text(m)))

    p.source(PERSON, turn=LEFT, horn_seq=5)
    time.sleep(0.5)
    os.kill(pid, signal.SIGKILL)
    t0 = time.monotonic()
    new = pid
    while new in (pid, None) and time.monotonic() - t0 < 15:
        time.sleep(0.02)
        new, new_parent = service()
    step("kill -9: the supervisor starts it again", new not in (pid, None) and new_parent == parent,
         "pid %s -> %s after %.2f s" % (pid, new, time.monotonic() - t0))
    m, s = p.wait(lambda m: m.left and not m.right, 15)
    step("it answers again", m is not None and m.why == "left person", "%.2f s later: %s" % (s, text(m)))
    time.sleep(1)
    step("and sounds no horn for the old press", m is not None and not any(m.sound for _, m in p.since(t0)))
    p.source(PERSON, turn=LEFT, horn_seq=6)
    m, _ = p.wait(lambda m: m.sound == HORN, 2)
    step("but for a new one", m is not None, text(m))
    p.stop("source%d" % PERSON)
    m, s = p.wait(lambda m: not (m.left or m.right), 6)
    step("silent again: blinkers off", m is not None and s < 3.1, "after %.2f s" % s)


main()
print("%s" % ("FAILED: %d" % failed if failed else "all steps passed"))
sys.stdout.flush()
os._exit(1 if failed else 0)
