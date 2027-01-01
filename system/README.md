# system

`system.art` and every deployable system composition. A composition is one process; the supervisor starts and restarts it.

| Package | Process | Nodes | What |
|---|---|---|---|
| `chair/component.art` | `signals` | `ChairSignals` (chariot-vehicle) | lamps and sounds. Alone in its process, so that its end never touches the MAVLink connector |

The nodes are in the components; here are only the compositions. `scripts/gen_system.sh` generates from them `apps/` (a program for each
process), `proto/` and `manifest/chair/manifest.py`; all of it is tracked. `manifest/chair/executor.py` is the supervisor's tree,
`manifest/chair/rig.py` puts the processes on a machine.

Start it on a host (in a container, see `tests/signals/run_signals.sh`), with a Theia checkout at the commit of the lock:

```sh
scripts/gen_system.sh <chariot-contracts checkout> <chariot-vehicle checkout> --links
source <Theia checkout>/env.sh
theia manifest chair && theia install chair && theia start -d        # and: theia stop
```
