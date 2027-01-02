"""Rig `ai64`: the chair's computer, a BeagleBone AI-64. Its folder is called `chariot-chair` because Theia names the software
package after it (`theia release-swp`): chariot-chair-<version>-trixie-arm64.

The tree of a package is the whole tree of the board, so Theia's services are in it, too, as the board's runtime starts them: without
them the board could not be seen or updated. The machine is called `master` as in the runtime's own manifest.

The connector's endpoint is the default of system/vehicle/package.art, serial:/dev/ttyRPMSG0. `theia release-swp` puts no
config/<process>.json into a package, so for a process the defaults that are compiled in hold, unless its file is given as an asset:
scripts/package_files.py does that for the processes named in manifest/chair/settings.py. Nothing here may change another one's parameter.
"""
import copy
import importlib.util
import os
import sys

from artheia.manifest.algebra import Explicit
from artheia.manifest.supervisor import RestartStrategy, SupervisorNode

from manifest.chair import executor as _chair_tree
from manifest.chair import manifest as _chair
from manifest.chair import settings
from manifest.chair.on_machine import on_machine


def _services(module):
    """Theia's own manifest/services/<module>.py, of the checkout that builds."""
    path = os.path.join(os.environ["THEIA_ROOT"], "manifest", "services", module + ".py")
    spec = importlib.util.spec_from_file_location("_theia_services_" + module, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = m
    spec.loader.exec_module(m)
    return m


_svc, _svc_tree = _services("manifest"), _services("executor")

# Not started, as in the runtime's own rig: network, firewall, clock and the shared-memory broker want settings of the site.
_HELD_BACK = ("nm", "fw", "tsync", "rds")
PROCESS_NODES = {n: dict(m, run_on_start=False) if n in _HELD_BACK else m
                 for n, m in dict(_svc.PROCESS_NODES, **_chair.PROCESS_NODES).items()}
PROCESS_PARAMS = settings.apply(copy.deepcopy(dict(_svc.PROCESS_PARAMS, **_chair.PROCESS_PARAMS)))
PROCESS_CONFIG_DEFAULTS = dict(_svc.PROCESS_CONFIG_DEFAULTS, **_chair.PROCESS_CONFIG_DEFAULTS)

SUPERVISORS = [SupervisorNode(name="root", strategy=RestartStrategy.ONE_FOR_ALL, children=["services_sup", "chair_sup"])] + [
    s for s in _svc_tree.SUPERVISORS + _chair_tree.SUPERVISORS if s.name != "root"]

RIG = on_machine(_svc.DEPLOYMENT.combine(_chair.DEPLOYMENT), "master", "aarch64", PROCESS_NODES, ["services", "chair"],
                 role=Explicit("master"), etcd=Explicit(True), cores={0, 1})
