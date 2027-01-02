# system

`system.art` and every deployable system composition. A composition is one process; the supervisor starts and restarts it.

| Package | Process | Nodes | What |
|---|---|---|---|
| `chair/component.art` | `vehicle` | `MavCtrl`, `MavLink` (chariot-vehicle) | the MAVLink connector, the only way to the controller |
| | `guard` | `ChairGuard`, `WcArbiter` (chariot-motion) | follows the planner's way, stops for what is missing, looks at every command once more; and the gate that decides whether a command goes to the connector |
| | `perception` | `CamCtrl`, `CamSource`, `SprMeteor`, `GroundMapper` (chariot-perception) | four cameras, the network, the ground map and the tracks |
| | `drive` | `ChairRules` (chariot-intent), `ChairPlanner` (chariot-motion) | ten times a second a permission, and a way with a way to come to rest |
| | `signals` | `ChairSignals` (chariot-vehicle) | lamps and sounds. Alone in its process, so that its end never touches the connector |
| `chairsim/component.art` | `world` | `ChairWorld` (`sim/chairworld`) | **tests only, in the rig `sim` alone:** a drawn world sends the map and the tracks in the place of perception |

The nodes are in the components; here are only the compositions. `scripts/gen_system.sh` generates from them `apps/` (a program for each
process), `proto/` and `manifest/chair/manifest.py`; all of it is tracked. `manifest/chair/executor.py` is the supervisor's tree: each
process has a supervisor of its own, and one that ends again and again is left stopped while the others go on.

## Why these processes

The board has two A72 cores and 2 GB. A process more costs a few MB, and each message between two of them a way through the kernel. A process less means
that one fault ends more. So what shares much data, or is of no use without the other, shares a process:

- **perception**: cameras, network, ground map and tracks. Whole pictures stay inside; only the map and the tracks leave. It is the largest and has
  the most foreign code, so it is the likeliest to end. It may start again three times in ten minutes and no more: the accelerator keeps what a killed process had loaded.
- **drive**: rules and planner. One without the other drives nothing, and the planner answers each permission.
- **guard**: small, and alone with the gate. When perception or the drive ends, it is what brings the chair to a stop along the way that it still has. The
  gate is with it because a command needs both: if this process ends, no command reaches the connector, whose own rule ends the drive after 300 ms.
- **vehicle** and **signals** as they were.

## Two rigs

| Rig | Machine | Controller |
|---|---|---|
| `manifest/sim` | a PC, without Theia's services | ArduRover's simulator, `tcp:127.0.0.1:5760` |
| `manifest/chariot-chair` | `ai64`: the chair's BeagleBone AI-64, with Theia's services | `serial:/dev/ttyRPMSG0`, the default of the `.art` file |

On a PC (in a container, see `tests/chair/run_chair.sh`), with a Theia checkout at the commit of the lock:

```sh
scripts/gen_system.sh <chariot-contracts checkout> <chariot-vehicle checkout> <chariot-motion checkout> <chariot-perception checkout> <chariot-intent checkout> --links
source <Theia checkout>/env.sh
theia manifest sim && theia install sim && theia start -d        # and: theia stop
```

The package for the board is called after the rig, `chariot-chair`; the application in it is `chair`. The device type is the kind of board:

```sh
theia manifest chariot-chair
theia release-swp chair --arch ai64 --swp-version <version> --requires-runtime 0.3.12 --fleet chariot-ai64 --health deploy/ai64/health --gate wait_s=180,hook_timeout_s=60
```

The updater gives a release `wait_s` seconds to answer and to run, 60 if the package says nothing, and then goes back. On the way back it takes the number of the release
that it goes back to, so `THEIA_OTA_HEALTH_WAIT_S=180` belongs in the environment of every `mender-update install` and `rollback` as long as that one may say nothing.

Before it, `scripts/package_files.py <chariot-perception checkout> --assets dist/manifest/master/config` prints the `--asset` arguments for the calibration and
`config/perception.json` (`manifest/chair/settings.py`); the other processes run with the defaults that are compiled in. The locked Theia's toolchain for arm64
names no optimisation: put `build --copt=-O2 --copt=-DNDEBUG` into `.bazelrc.user` until it does. The user `theia` must be allowed to open the port.

## What is missing for a chair that drives

- **No model is released**, so a package has none: the perception process runs, says so, shows nothing as free, and the chair stands.
- **Nobody wishes.** The rules drive only after a `Wish`; the display that sends it is not in this package, and nobody sends a `SignalRequest`
  for blinkers and horn either. The tests play that part.
- **No driving by itself indoors:** engaging needs a position, and so the controller's GPS.
- **After a hard end of the supervisor while it drives** the controller stops by its own limit (ArduRover 3 s, the chair's firmware 300 ms)
  and stays armed in GUIDED. The new arbiter does not take that over: `ENGAGE` is refused, and `DISENGAGE` changes nothing. A person disarms.
