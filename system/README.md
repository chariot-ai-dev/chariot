# system

`system.art` and every deployable system composition. A composition is one process; the supervisor starts and restarts it.

| Package | Process | Nodes | What |
|---|---|---|---|
| `chair/component.art` | `vehicle` | `MavCtrl`, `MavLink` (chariot-vehicle) | the MAVLink connector, the only way to the controller |
| | `motion` | `WcTraj`, `WcCtrl`, `WcArbiter` (chariot-motion) | path, path follower, and the gate that decides whether a command goes to the connector |
| | `signals` | `ChairSignals` (chariot-vehicle) | lamps and sounds. Alone in its process, so that its end never touches the connector |

The nodes are in the components; here are only the compositions. `scripts/gen_system.sh` generates from them `apps/` (a program for each
process), `proto/` and `manifest/chair/manifest.py`; all of it is tracked. `manifest/chair/executor.py` is the supervisor's tree: each
process has a supervisor of its own, and one that ends again and again is left stopped while the others go on.

## Two rigs

| Rig | Machine | Controller |
|---|---|---|
| `manifest/sim` | a PC, without Theia's services | ArduRover's simulator, `tcp:127.0.0.1:5760` |
| `manifest/chariot-chair` | `ai64`: the chair's BeagleBone AI-64, with Theia's services | `serial:/dev/ttyRPMSG0`, the default of the `.art` file |

On a PC (in a container, see `tests/chair/run_chair.sh`), with a Theia checkout at the commit of the lock:

```sh
scripts/gen_system.sh <chariot-contracts checkout> <chariot-vehicle checkout> <chariot-motion checkout> --links
source <Theia checkout>/env.sh
theia manifest sim && theia install sim && theia start -d        # and: theia stop
```

The package for the board is called after the rig, `chariot-chair`; the application in it is `chair`. The device type is the kind of board:

```sh
theia manifest chariot-chair
theia release-swp chair --arch ai64 --swp-version <version> --requires-runtime 0.3.12 --fleet chariot-ai64 --health deploy/ai64/health
```

A package carries no `config/<process>.json`: on the board the defaults that are compiled in hold. The user `theia` must be allowed to
open the port.

## What is missing for a chair that drives

- **Nobody asks it to.** The arbiter drives only after `WcCtlIf.Request(ENGAGE)`, and `WcTraj` only after `WcTrajIf.Start`. The display and
  the rules that send them are not in this package, and nobody sends a `SignalRequest` for blinkers and horn either. The tests play that part.
- **No stop before obstacles:** `grid_stop` is off, since no perception runs. So only with a person who watches, or simulated.
- **No driving by itself indoors:** engaging needs a position, and so the controller's GPS.
- **After a hard end of the supervisor while it drives** the controller stops by its own limit (ArduRover 3 s, the chair's firmware 300 ms)
  and stays armed in GUIDED. The new arbiter does not take that over: `ENGAGE` is refused, and `DISENGAGE` changes nothing. A person disarms.
