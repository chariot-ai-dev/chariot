#!/usr/bin/env python3
"""The chair's processes under a supervisor with the file capabilities of a target: none of them holds one, and the check after an
update (deploy/ai64/health) sees the connector's port. run_chair.sh installs the rig `sim` and gives the supervisor its capabilities.

The port is a pseudo terminal at which nobody answers. One line for each step, PASS or FAIL. Exit status 0: no step failed.
"""
import json
import os
import pty
import subprocess
import tty

import stack
from stack import process, step, wait

ALL = ("vehicle", "motion", "signals")
SYS_NICE = 1 << 23
RELEASE = stack.CONFIG.parent / "releases/local"


def tree(change):
    f = stack.CONFIG / "executor.json"
    t = json.loads(f.read_text())
    change(t)
    f.write_text(json.dumps(t, indent=2))


def workers(node):
    return [w for c in node.get("children", []) for w in ([c] if "start_cmd" in c else workers(c))]


def control(t):
    """One more child, which is not the chair's: it shows what the supervisor hands on."""
    t["children"].append({"name": "control_sup", "strategy": "one_for_one", "max_restarts": 3, "max_seconds": 5, "children": [
        {"name": "control", "start_cmd": ["/usr/bin/sleep", "1000"], "restart": "permanent", "shutdown": 1000, "type": "worker",
         "modules": [], "env": {}, "nodes": []}]})


def control_pid():
    """`sleep` alone would not do: the container itself runs one."""
    sup = process("supervisor")[0]
    return next((int(d) for d in os.listdir("/proc") if d.isdigit() and name_and_parent(d) == ("sleep", sup)), None)


def name_and_parent(pid):
    try:
        name, rest = open("/proc/%s/stat" % pid).read().rsplit(")", 1)
        return name.split("(", 1)[1], int(rest.split()[1])
    except OSError:
        return None, None


def real_time(t):
    next(w for w in workers(t) if w["name"] == "signals")["nodes"][0].update(sched="fifo", sched_prio=5)


def caps(pid):
    """Of every thread: (inheritable, permitted, effective, ambient)."""
    out = []
    for t in os.listdir("/proc/%d/task" % pid):
        s = dict(line.split(":\t", 1) for line in open("/proc/%d/task/%s/status" % (pid, t)).read().splitlines() if ":\t" in line)
        out.append(tuple(int(s[k], 16) for k in ("CapInh", "CapPrm", "CapEff", "CapAmb")))
    return out


def health(port):
    r = subprocess.run(["sh", str(stack.ROOT / "deploy/ai64/health")], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                       env=dict(os.environ, CHAIR_PORT=port, THEIA_RELEASE=str(RELEASE)), timeout=30)
    return r.returncode, r.stdout.strip()


def up():
    wait(lambda: all(process(p)[0] for p in ALL) and control_pid(), 20)
    wait(lambda: False, 3)                           # until their threads run


def main():
    master, slave = pty.openpty()
    tty.setraw(slave)
    port = os.ttyname(slave)
    os.chmod(port, 0)
    f = stack.CONFIG / "vehicle.json"
    d = json.loads(f.read_text())
    d["nodes"]["mav_ctrl"]["endpoint"] = "serial:" + port
    f.write_text(json.dumps(d, indent=2))
    tree(control)
    stack.start()
    up()

    sup, other = caps(process("supervisor")[0])[0], caps(control_pid())[0]
    step("the supervisor has capabilities, as on a target", sup[1] & SYS_NICE and sup[2] & SYS_NICE, "CapPrm %x" % sup[1])
    step("and hands cap_sys_nice on to another child", other[2] == SYS_NICE and other[3] == SYS_NICE, "CapEff %x" % other[2])
    for p in ALL:
        c = caps(process(p)[0])
        step("%s holds none, in every thread" % p, len(c) > 1 and not any(any(t) for t in c), "%d threads" % len(c))

    rc, said = health(port)
    step("health: a port that it may not open", rc == 1 and "has not opened" in said, "%d: %s" % (rc, said))
    os.chmod(port, 0o600)
    wait(lambda: health(port)[0] == 0, 15, 0.5)      # the connector tries again by itself
    rc, said = health(port)
    step("health: the port is open", rc == 0 and said.endswith("holds " + port), "%d: %s" % (rc, said))
    rc, said = health("/dev/no-such-port")
    step("health: no port at all", rc == 0 and "is not there" in said, "%d: %s" % (rc, said))

    stack.theia("stop")
    tree(real_time)
    stack.start()
    up()
    pid = process("signals")[0]
    c = caps(pid)
    fifo = [t for t in os.listdir("/proc/%d/task" % pid) if os.sched_getscheduler(int(t)) == os.SCHED_FIFO]
    step("a node with a priority in the tree keeps it, and gets the priority", all(t[2] == SYS_NICE for t in c) and len(fifo) >= 1,
         "%d of %d threads in real time" % (len(fifo), len(c)))
    step("the others still hold none", not any(any(t) for p in ("vehicle", "motion") for t in caps(process(p)[0])))
    os.close(master)


try:
    main()
except Exception as e:                               # noqa: BLE001
    step("no exception", False, repr(e))
stack.finish()
