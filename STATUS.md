# Status: driving and board software

2027-01-01. **Nothing has driven a real chair, and nothing is approved for one.** Everything about driving below ran in simulation on a PC. What was measured
on the board says so. "Not published" means: written and tested locally, not in the public repository yet.

## Driving

| Part | Where | State |
|---|---|---|
| Cockpit: the simulated chair in CARLA, driven from a browser | chariot-workbench, chariot-hmi | Runs. One-button joystick, hand drive with warnings only, automatic among people, backing up, tight corners, parking by touch or word. **Its planner is a stand-in**, and ground and people are the simulator's truth. Not published |
| Crowd hall: many people, no pictures | chariot-workbench | Runs. The cockpit's planner alone arrived in 48 of 48 runs. **The whole chair with its guards mostly stands in dense crowds:** 21 of 24 runs arrived at 0.1 persons/m², 10 of 24 at 0.2, 1 of 24 at 0.3. Not published |
| Rules: when to go, wait, stop, hand over | chariot-intent | Distances as words, one last check before every command. Run in small scenes, random streets and SUMO. "Never on a car road by itself" is **not proven**; known faults are in `behaviour/ROAD.md`. Parking and streams of people: not published. The rules do not decide for the product planner yet |
| Speed limit 1.5 m/s | chariot-vehicle, chariot-motion, simulators | Set. Not published, on no board |
| Joystick and radio receiver, parking brake, stop rules | ArduPilot fork `perotheia/ardupilot`, branch `ai64`, `c6f8327` | 175 simulator cases pass, reviewed. **Known fault:** arming the chair while a hand already holds the stick opens the brake after 0.3 s without a new grip. Fix, radio arming switch and more guarded parameters are written, not published |
| Joystick firmware (ESP32-C3) | chariot-firmware `0aa0769` | Unit tests pass, reviewed. **Still has the older rule with grip and mode button**, not the one button. Not run on hardware, not calibrated |
| MAVLink link from Linux to the controller | chariot-vehicle | In the release; drives the simulated ArduRover. The last review is not finished, and the joint run with the new receiver is still to do |
| Terrain map, objects around the chair | chariot-spatial, chariot-testing | Map in the release. Objects: the way ahead is within its bounds on drawn scenes, **beside the path it failed** (see the release note) |
| Planner's solver | chariot-third-party | Libraries pinned. The generated C code is to run in every simulation and on the board; it does not drive the chair yet |
| Product planner, perception, display | chariot-motion, chariot-perception, chariot-hmi | They build and their unit tests pass. Not running together yet. **The product planner does not stop before obstacles by default.** No visual model is fitted |
| Lamps and sounds | chariot-contracts, chariot-vehicle, `system/` here | Service with unit tests and its own process for the supervisor. No lamp, no sounder. Not published |

## Board (BeagleBone AI-64)

| Part | State |
|---|---|
| Board | Runs Debian 13 on the bench. Fan under kernel control since 2027-01-01 |
| Accelerator | Measured 2027-01-01: a 16-bit network with four cameras takes about 40 ms, the network alone |
| Pictures over Ethernet | Programs tried on a PC with a stand-in for the accelerator. No result on the board yet |
| Controller images | Build reproducibly. The `hil` image simulates the chair inside the firmware and has no motor code. The released one has not run on the board |
| Earlier board runs (prototype, November) | An older `hil` image booted, armed and drove its simulated chair. Exchange of simulated sensor data with Linux failed; the corrected tools were never tried |
| Driving software | Not installed. The owner agreed to install it, as one Theia package with the supervisor running every process |
| Camera nodes (ESP32-C3) | Draft of frame, pins and lamp logic with host tests. Nothing wired, no node program. Not published |
| Never tested on the board | Real motor outputs, brakes, joystick, radio, IMU, GPS |

## Release v0.1.0-sim

The prototype is moved into the project, and it can be tested in the simulator: no more, no less. What each subsystem does, its tests and its known
faults: [releases/v0.1.0-sim.md](releases/v0.1.0-sim.md). **The visual model is not fitted.** Everything new since 2026-12-30 is outside this release.

## Order of the next steps

1. **Now: hardware in the loop, motor power disconnected.**
   - Perception on the board's accelerators, with CARLA pictures over Ethernet. CARLA runs asynchronously on the bench PC.
   - The `hil` image on the controller: start, loop time, link to Linux, a stop when Linux dies. It does not test the brake and stop rules.
   - The driving software as one Theia package under the supervisor.
2. Updates over the air from the ground station.
3. In the simulator, beside it: the new receiver joins the lock; fault handling (one camera lost: slow and careful; none: stop); stopping before obstacles
   on; rules, product planner, map and display run together and replace the cockpit's stand-ins.
4. The one-button rule in the stick's firmware and the receiver. Then the image with all guards on, wheels off the ground: brakes, directions, stop times,
   joystick, radio.
5. Measurements on the chair, without a person first: braking distance, true speed, outline with the casters across.

Steps 4 and 5 each need the owner's go, and so does every new image on the board.
