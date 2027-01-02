"""The supervisor's tree for system/chairsim/component.art (tests only). Edited by hand; gen-manifest keeps it while the processes are the same."""
from __future__ import annotations

from artheia.manifest.supervisor import OnLimit, RestartStrategy, SupervisorNode

SUPERVISORS: list[SupervisorNode] = [
    SupervisorNode(name="root", strategy=RestartStrategy.ONE_FOR_ALL, children=["world_sup"]),
    SupervisorNode(name="world_sup", strategy=RestartStrategy.ONE_FOR_ONE, on_limit=OnLimit.STOP_GROUP, children=["world"]),
]
