#!/usr/bin/env python3
"""The signal service as others see it: over TIPC, while the Theia supervisor runs it. run_chair.sh installs the rig `sim`.

The test is the sources of SignalRequest and the connector (MavState, MavHealth, EgoState), and it listens to SignalState.
One line for each step, PASS or FAIL. Exit status 0: no step failed.
"""
import json
import os
import signal
import time

import stack
from stack import process, step
from stack import signal_text as text

PERSON, DRIVE = 1, 2
LEFT, RIGHT = 1, 2
HORN = 2
LINK_UP = 2
HOLD, GUIDED = 4, 15


def alone():
    """Of the chair's processes the supervisor starts only `signals`: the test is the connector."""
    f = stack.CONFIG / "executor.json"
    tree = json.loads(f.read_text())

    def visit(node):
        if node["name"] in ("vehicle", "guard", "world"):
            node["run_on_start"] = False
        for child in node.get("children", []):
            visit(child)
    visit(tree)
    f.write_text(json.dumps(tree, indent=2))


def main():
    alone()
    stack.start()
    ear = stack.connect([("system.signals", "SignalState")])
    feeds = stack.Feeds(ear)

    def source(source, **fields):
        feeds.set("source%d" % source, 0.3, "system.signals", "SignalRequest", source=source, **fields)

    def wait(cond, timeout):
        return ear.wait("SignalState", cond, timeout)

    def since(t0):
        return ear.since("SignalState", t0)

    m, _ = wait(lambda m: True, 10)
    pid, parent = process("signals")
    step("the supervisor runs the service", m is not None and parent == process("supervisor")[0], "pid %s, parent %s" % (pid, parent))
    t0 = time.monotonic()
    time.sleep(3)
    got = since(t0)
    step("SignalState at 10 Hz, dark", 27 <= len(got) <= 32 and not any(m.left or m.right or m.stop or m.tail or m.sound or m.why
         for _, m in got), "%d in 3 s; %s" % (len(got), text(got[-1][1] if got else None)))

    source(PERSON, turn=LEFT, light=2, horn_seq=4)
    m, s = wait(lambda m: m.left, 2)
    step("a person wants left, and the tail light", m is not None and not m.right and m.tail and m.period_ms == 667 and
         m.on_ms == 333 and m.outputs == 0 and m.why == "left person", "after %.0f ms: %s" % (s * 1e3, text(m)))
    step("the answer comes at once", s < 0.08, "%.0f ms" % (s * 1e3))
    source(DRIVE, turn=RIGHT)
    m, _ = wait(lambda m: m.right, 1.5)
    step("the chair's wish does not win", m is None, text(m))
    source(PERSON, turn=LEFT, light=2, horn_seq=5)
    t0 = time.monotonic()
    m, _ = wait(lambda m: m.sound == HORN, 2)
    time.sleep(2)
    step("one press, one horn", m is not None and len({m.sound_seq for _, m in since(t0) if m.sound == HORN}) == 1, text(m))

    feeds.stop("source%d" % PERSON, "source%d" % DRIVE)
    m, s = wait(lambda m: not (m.left or m.right), 6)
    step("the sources fall silent: blinkers off", m is not None and s < 3.1, "after %.2f s (valid for 1 s, then whole blinks)" % s)

    feeds.set("state", 0.1, "system.mavlink", "MavState", link=LINK_UP, armed=True, samples=1, mode=GUIDED)
    feeds.set("health", 0.5, "system.mavlink", "MavHealth", link=LINK_UP)
    time.sleep(0.3)
    t0 = time.monotonic()
    time.sleep(5)
    step("armed without a position: dark", not any(m.left or m.right or m.stop for _, m in since(t0)), text(ear.last("SignalState")))
    feeds.set("state", 0.1, "system.mavlink", "MavState", link=LINK_UP, armed=True, samples=1, mode=HOLD)
    m, _ = wait(lambda m: m.stop, 2)
    step("the same in HOLD: stop lamp, no blinking", m is not None and not m.left and m.why == "stop holds", text(m))
    feeds.set("state", 0.1, "system.mavlink", "MavState", link=LINK_UP, armed=True, samples=1, mode=GUIDED)
    feeds.set("ego", 0.04, "system.contracts", "EgoState", speed=0.0)
    m, _ = wait(lambda m: m.why == "stop stands", 2)
    step("armed and standing: stop lamp", m is not None, text(m))
    feeds.stop("state", "health", "ego")
    m, s = wait(lambda m: m.left and m.right, 3)
    step("the connector falls silent: both blink", m is not None and m.why.startswith("both link lost") and 0.8 < s < 1.3,
         "after %.2f s: %s" % (s, text(m)))

    source(PERSON, turn=LEFT, horn_seq=5)
    time.sleep(0.5)
    os.kill(pid, signal.SIGKILL)
    t0 = time.monotonic()
    new, s = stack.wait(lambda: process("signals")[0] not in (pid, None) and process("signals"), 15)
    step("kill -9: the supervisor starts it again", bool(new) and new[1] == parent, "pid %s -> %s after %.2f s" % (pid, new and new[0], s))
    m, s = wait(lambda m: m.left and not m.right, 15)
    step("it answers again", m is not None and m.why == "left person", "%.2f s later: %s" % (s, text(m)))
    time.sleep(1)
    step("and sounds no horn for the old press", m is not None and not any(m.sound for _, m in since(t0)))
    source(PERSON, turn=LEFT, horn_seq=6)
    m, _ = wait(lambda m: m.sound == HORN, 2)
    step("but for a new one", m is not None, text(m))
    feeds.stop("source%d" % PERSON)
    m, s = wait(lambda m: not (m.left or m.right), 6)
    step("silent again: blinkers off", m is not None and s < 3.1, "after %.2f s" % s)


try:
    main()
except Exception as e:                               # noqa: BLE001
    step("no exception", False, repr(e))
stack.finish()
