# Status: driving and board software

2026-12-30. Everything here ran in simulation on a PC. **Nothing below has run on a board, and nothing is approved for a chair.**

## Driving

| Part | Where | State |
|---|---|---|
| Joystick and radio receiver, parking brake, stop rules | ArduPilot fork `perotheia/ardupilot`, branch `ai64`, `c6f8327` | 175 simulator cases pass, reviewed. **Known fault:** arming the chair while a hand already holds the stick opens the brake after 0.3 s without a new grip. Fix, radio arming switch and more guarded parameters are written, not published |
| Joystick firmware (ESP32-C3) | chariot-firmware `0aa0769` | Unit tests pass, reviewed. Prototype stick, not calibrated |
| MAVLink link from Linux to the controller | chariot-vehicle | Published, in the release; drives the simulated ArduRover. The last review is not finished, and the joint run with the new receiver is still to do |
| Rules: when to go, wait, stop, hand over | chariot-intent | Run in small scenes and in SUMO. The worst faults of "never on a car road by itself" are repaired; the rule is **not proven**, see `behaviour/README.md`. The rules do not decide for the planner yet |
| Terrain map from the cameras | chariot-spatial | Repaired after the review, in the release |
| Objects around the chair | chariot-spatial, chariot-testing | Final test on drawn scenes is running |
| Motion planner, camera perception, display | chariot-motion, chariot-perception, chariot-hmi | Moved from the prototype; they build and their unit tests pass. Not running together yet. **The planner does not stop before obstacles by default** |

## Board (BeagleBone AI-64)

| Part | State |
|---|---|
| Controller images | Build reproducibly. The `hil` image simulates the chair inside the firmware and has no motor code |
| Earlier board runs (prototype, November) | An older `hil` image booted, armed and drove its simulated chair. Exchange of simulated sensor data with Linux failed; the corrected tools were never tried |
| Never tested on the board | Real motor outputs, brakes, joystick, radio, IMU, GPS |

## Release v0.1.0-sim

The prototype is moved into the project, and it can be tested in the simulator: no more, no less. What each subsystem does, its tests and its known
faults: [releases/v0.1.0-sim.md](releases/v0.1.0-sim.md). **The visual model is not fitted.**

## Order of the next steps

1. In the simulator: the new receiver joins the lock; fault handling (one camera lost: slow and careful; none: stop); stopping before obstacles on;
   rules, planner, map and display run together.
2. `hil` image of this release on the board, motor power disconnected: start, loop time, the real link between Linux and the controller, a stop when
   Linux dies, stamps after a restart of the controller. It has no motor code, so it does not test the brake and stop rules.
3. Image with all guards on, wheels off the ground: brakes, directions, stop times, joystick, radio.
4. Measurements on the chair, without a person first: braking distance, true speed, outline with the casters across.

Steps 2 and 3 each need the owner's go.
