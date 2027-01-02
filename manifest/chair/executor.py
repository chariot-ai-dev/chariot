"""The supervisor's tree for system/chair/component.art. Edited by hand; gen-manifest keeps it while the processes are the same.

Each process has a supervisor of its own, so that its end restarts nothing else. One that ends again and again (more than three
times in five seconds) is left stopped and the others go on: lamps that crash must not take the connector with them, and the
services that bring an update must live when a program of the chair does not. A chair without `vehicle` or `guard` does not drive
by itself; its controller and the joystick need neither.

`perception` may be started again three times in ten minutes, and no more. The accelerator keeps the networks of a process that was
killed: after some such ends it takes none at all until the computer starts anew. Then the map stays away, the guard says so by name,
and the chair stands; the rest lives on. It gets SIGTERM and five seconds to give its network back before SIGKILL (Theia's default).

WHICH PROCESSES, AND WHY NOT FEWER. Two A72 cores and 2 GB. A process more costs some MB and, for every message between two of them, a way
through the kernel; a process less means that one fault ends more. So what shares much data, or is of no use without the other, shares one:
  vehicle     the connector and its byte channel
  perception  cameras, network, ground map, tracks: whole pictures stay inside, only the map and the tracks leave. It is the largest,
              with the most foreign code, so the likeliest to end
  drive       rules and planner: one without the other drives nothing, and the planner answers each permission
  guard       follower, last check and the gate. Alone and small: when perception or drive end, it is what brings the chair to a stop
  signals     lamps and sounds
"""
from __future__ import annotations

from artheia.manifest.supervisor import OnLimit, RestartStrategy, SupervisorNode

_PROCESSES = ["vehicle", "guard", "perception", "drive", "signals"]
_LIMITS = {"perception": {"max_restarts": 3, "max_seconds": 600}}

SUPERVISORS: list[SupervisorNode] = [
    SupervisorNode(name="root", strategy=RestartStrategy.ONE_FOR_ALL, children=["chair_sup"]),
    SupervisorNode(name="chair_sup", strategy=RestartStrategy.ONE_FOR_ONE, children=[p + "_sup" for p in _PROCESSES]),
] + [
    SupervisorNode(name=p + "_sup", strategy=RestartStrategy.ONE_FOR_ONE, on_limit=OnLimit.STOP_GROUP, children=[p], **_LIMITS.get(p, {}))
    for p in _PROCESSES
]
