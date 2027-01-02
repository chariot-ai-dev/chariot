#!/usr/bin/env python3
"""The chair's own perception process on a PC: no camera sends, and there is no accelerator. What is asked of it then: it runs and goes on
running, says what is missing, shows nothing as free, and the chair stands whatever the permission says. That it SEES is not tested here.
One line for each step, PASS or FAIL. Exit status 0: no step failed. run_chair.sh installs the rig `sim` with CHAIR_EYES=product and starts this.
"""
import math
import os
import signal
import subprocess
import time

import drive_probe
import stack
from drive_probe import Person, Simulator, quiet, restarted
from product_probe import GOAL, REASON
from stack import process, step, wait

NO_RUNTIME, WAITING = 1, 1                           # MeteorModel, CamState
BROKER_S = 60                                        # a process that needs the shared-memory broker ends after so long without it
drive_probe.LISTEN += [("system.camingest", "CamHealth"), ("system.meteor", "MeteorStat")]


def memory(pid):
    """Resident memory in MB, and the seconds of CPU so far."""
    rss = next(int(line.split()[1]) for line in open("/proc/%d/status" % pid) if line.startswith("VmRSS"))
    t = open("/proc/%d/stat" % pid).read().rsplit(")", 1)[1].split()
    return rss / 1024, (int(t[11]) + int(t[12])) / os.sysconf("SC_CLK_TCK")


def main():
    sim = Simulator()
    sim.start()
    stack.start()
    me = Person(driver=False)
    t0 = time.monotonic()
    ok, _ = wait(lambda: process("perception")[0], 20)
    pid = process("perception")[0]
    step("the perception process runs, and no drawn world", ok and not process("world")[0], "pid %s" % pid)
    ok, s = wait(lambda: me.ear.last("CamHealth", 2) and me.ear.last("MeteorStat", 2) and me.ear.last("MeteorStat").model == NO_RUNTIME, 20)
    cams, net = me.ear.last("CamHealth"), me.ear.last("MeteorStat")
    step("the cameras: four set up, none sends", cams and len(cams.cams) == 4 and all(c.configured and c.state == WAITING for c in cams.cams),
         ", ".join("%s %d %s" % (c.url, c.state, c.error) for c in cams.cams) if cams else "no CamHealth")
    step("they have their calibration", cams and not any("cannot open" in c.error for c in cams.cams))
    step("the network says what is missing", ok and net.error and "rig_poses" not in net.error, net.error if net else "no MeteorStat")
    ok, s = wait(lambda: me.ear.last("PoseOdom", 0.3) and me.mode(), 120)
    step("the controller is there, the pose comes", ok, "after %.1f s" % s)
    me.release(sim)
    t, p = time.monotonic(), me.ear.last("PoseOdom")
    for i in range(5):                               # the person wishes to go 5 m ahead; again only if it was not heard: each wish is a new one
        me.ear.send("system.drive", "Wish", seq=int(time.monotonic() * 10), t_ns=time.monotonic_ns(), valid_ms=2000, source=1, kind=GOAL,
                    x=p.x + 5 * math.cos(p.heading), y=p.y + 5 * math.sin(p.heading))
        if wait(lambda: me.ear.last("DrivePermit").has_goal, 1)[0]:
            break
    # no map at all, or the first one, in which nothing is seen, and then there are no tracks
    named, s = wait(lambda: REASON[me.ear.last("DrivePermit").reason] in ("no_map", "no_tracks"), 5)
    still = quiet(sim, 3)
    after = [q for _, q in me.ear.since("DrivePermit", t + s + 1.5)]
    step("a wish: the chair stands, and the rules name what is missing", named and still and me.ear.last("DrivePermit").has_goal and
         after and all(q.v_max == 0 and REASON[q.reason] in ("no_map", "no_tracks") for q in after), "%s after %.1f s; %s" % (REASON[me.ear.last("DrivePermit").reason], s, me.mode()))
    time.sleep(max(0, BROKER_S + 10 - (time.monotonic() - t0)))
    step("a minute later it is the same process: it needs no broker", process("perception")[0] == pid, "pid %s" % process("perception")[0])
    (mb, cpu), t = memory(pid), time.monotonic()
    time.sleep(5)
    print("        %.0f MB, %.1f %% of a core, seeing nothing" % (mb, 100 * (memory(pid)[1] - cpu) / (time.monotonic() - t)), flush=True)
    os.kill(pid, signal.SIGKILL)
    new, s = restarted("perception", pid)
    step("killed: back by itself", new and wait(lambda: me.ear.last("CamHealth", 0.9), 5)[0] and quiet(sim, 3), "after %.2f s" % s)
    others = {p: process(p)[0] for p in ("vehicle", "guard", "drive", "signals")}
    for i in range(2):                               # the second and the third new start
        os.kill(new, signal.SIGKILL)
        new, s = restarted("perception", new)
        time.sleep(1)
    step("killed twice more: back each time", new, "after %.2f s" % s)
    os.kill(new, signal.SIGKILL)
    time.sleep(8)
    step("killed a fourth time in ten minutes: it stays away, the others live on", not process("perception")[0] and
         all(process(p)[0] == pid for p, pid in others.items()) and me.mode() == "MANUAL", str(others))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:                           # noqa: BLE001
        step("no exception", False, repr(e))
    subprocess.run(["pkill", "-x", "ardurover"])
    stack.finish()
