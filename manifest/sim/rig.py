"""Rig `sim`: the chair's processes on a PC, without Theia's services, against ArduRover's simulator on the same machine.

    theia manifest sim && theia install sim && theia start -d

What differs from the chair is only what is written here: the endpoint.
"""
import copy

from manifest.chair.executor import SUPERVISORS  # noqa: F401
from manifest.chair.manifest import DEPLOYMENT, PROCESS_CONFIG_DEFAULTS, PROCESS_NODES  # noqa: F401
from manifest.chair.manifest import PROCESS_PARAMS as _PARAMS
from manifest.chair.on_machine import on_machine

PROCESS_PARAMS = copy.deepcopy(_PARAMS)
PROCESS_PARAMS["vehicle"]["nodes"]["mav_ctrl"]["endpoint"] = "tcp:127.0.0.1:5760"

RIG = on_machine(DEPLOYMENT, "central", "x86_64", PROCESS_NODES, ["chair"], cores={0, 1, 2, 3})
