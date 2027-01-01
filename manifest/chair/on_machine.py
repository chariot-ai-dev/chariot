"""What the rigs share: the chair's processes (system/chair/component.art) on one machine."""
from artheia.manifest.algebra import Append, Explicit
from artheia.manifest.deployment import (
    ApplicationLayer, ApplicationSetLayer, DeploymentLayer, ExecutionLayer, MachineLayer, MachineSetLayer, ProcessLayer)


def on_machine(base, name, arch, processes, applications, **machine):
    """`base` with one machine, and every process and application of it there."""
    return base.combine(DeploymentLayer(
        machines=MachineSetLayer(machines={
            MachineLayer(name=name, arch=Explicit(arch), machine_states={"Startup", "Running"}, **machine),
        }),
        execution=ExecutionLayer(processes={
            Append(ProcessLayer(name=p, machine=Explicit(name))) for p in processes
        }),
        applications=ApplicationSetLayer(applications={
            Append(ApplicationLayer(name=a, host_machine=Explicit(name))) for a in applications
        }),
    ))
