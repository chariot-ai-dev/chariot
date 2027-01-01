"""The supervisor's tree for system/chair/component.art. Edited by hand; gen-manifest keeps it while the processes are the same.

Each process has a supervisor of its own, so that its end restarts nothing else. One that ends again and again (more than three
times in five seconds) is left stopped and the others go on: lamps that crash must not take the connector with them, and the
services that bring an update must live when a program of the chair does not. A chair without `vehicle` or `motion` does not drive
by itself; its controller and the joystick need neither.
"""
from __future__ import annotations

from artheia.manifest.supervisor import OnLimit, RestartStrategy, SupervisorNode

_PROCESSES = ["vehicle", "motion", "signals"]

SUPERVISORS: list[SupervisorNode] = [
    SupervisorNode(name="root", strategy=RestartStrategy.ONE_FOR_ALL, children=["chair_sup"]),
    SupervisorNode(name="chair_sup", strategy=RestartStrategy.ONE_FOR_ONE, children=[p + "_sup" for p in _PROCESSES]),
] + [
    SupervisorNode(name=p + "_sup", strategy=RestartStrategy.ONE_FOR_ONE, on_limit=OnLimit.STOP_GROUP, children=[p])
    for p in _PROCESSES
]
