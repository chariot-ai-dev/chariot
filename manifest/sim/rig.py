"""Rig `sim`: the chair's processes on a PC, without Theia's services, against ArduRover's simulator on the same machine, in a drawn world.

    theia manifest sim && theia install sim && theia start -d

What differs from the chair is only what is written here: the endpoint, and the process `world` (system/chairsim), which stands in the
place of perception. CHAIR_EYES=product: the chair's own perception runs and `world` does not; without cameras and the accelerator it says
so, and nothing is free. CHAIR_DRIVER=test: a test sends permissions and plans, and the
chair's own rules and planner are not started. CHAIR_WORLD, CHAIR_DENSITY, CHAIR_SEED choose another world when the manifest is made; CHAIR_ASKS=1: it is the person, too.
"""
import copy
import os

from artheia.manifest.supervisor import RestartStrategy, SupervisorNode

from manifest.chair import executor as _chair_tree
from manifest.chair import manifest as _chair
from manifest.chair import settings
from manifest.chair.on_machine import on_machine
from manifest.chairsim import executor as _sim_tree
from manifest.chairsim import manifest as _sim

# one of the two gives map and tracks, the other is not started
_off = {"world" if os.environ.get("CHAIR_EYES") == "product" else "perception"} | ({"drive"} if os.environ.get("CHAIR_DRIVER") == "test" else set())
PROCESS_NODES = {n: dict(m, run_on_start=False) if n in _off else m for n, m in dict(_chair.PROCESS_NODES, **_sim.PROCESS_NODES).items()}
PROCESS_CONFIG_DEFAULTS = dict(_chair.PROCESS_CONFIG_DEFAULTS, **_sim.PROCESS_CONFIG_DEFAULTS)
PROCESS_PARAMS = settings.apply(copy.deepcopy(dict(_chair.PROCESS_PARAMS, **_sim.PROCESS_PARAMS)))
PROCESS_PARAMS["vehicle"]["nodes"]["mav_ctrl"]["endpoint"] = "tcp:127.0.0.1:5760"
for _node in PROCESS_PARAMS["world"]["nodes"].values():
    _node.update(world=os.environ.get("CHAIR_WORLD", "sidewalk"), density=float(os.environ.get("CHAIR_DENSITY", "0.1")),
                 seed=int(os.environ.get("CHAIR_SEED", "1")), asks=os.environ.get("CHAIR_ASKS") == "1")

SUPERVISORS = [SupervisorNode(name="root", strategy=RestartStrategy.ONE_FOR_ALL, children=["chair_sup", "world_sup"])] + [
    s for s in _chair_tree.SUPERVISORS + _sim_tree.SUPERVISORS if s.name != "root"]

RIG = on_machine(_chair.DEPLOYMENT.combine(_sim.DEPLOYMENT), "central", "x86_64", PROCESS_NODES, ["chair", "chairsim"], cores={0, 1, 2, 3})
