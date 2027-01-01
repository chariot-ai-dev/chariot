"""The chair's processes on one x86_64 machine, "central": for tests on a host. A board gets a rig of its own.

manifest.py is generated from system/chair/component.art; executor.py is the supervisor's tree. `theia manifest chair`
reads RIG, SUPERVISORS and the PROCESS_* tables from here.
"""
from artheia.manifest.algebra import Append, Explicit
from artheia.manifest.deployment import (
    ApplicationLayer, ApplicationSetLayer, DeploymentLayer, ExecutionLayer, MachineLayer, MachineSetLayer, ProcessLayer)

from manifest.chair.executor import SUPERVISORS  # noqa: F401
from manifest.chair.manifest import (  # noqa: F401
    DEPLOYMENT, PROCESS_CONFIG_DEFAULTS, PROCESS_NODES, PROCESS_PARAMS)

RIG = DEPLOYMENT.combine(DeploymentLayer(
    machines=MachineSetLayer(machines={
        MachineLayer(name="central", arch=Explicit("x86_64"), cores={0, 1, 2, 3}, machine_states={"Startup", "Running"}),
    }),
    execution=ExecutionLayer(processes={
        Append(ProcessLayer(name=name, machine=Explicit("central"))) for name in PROCESS_NODES
    }),
    applications=ApplicationSetLayer(applications={
        Append(ApplicationLayer(name="chair", host_machine=Explicit("central"))),
    }),
))
