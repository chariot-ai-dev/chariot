# Status: driving and board software

2026-12-29, evening. Everything here ran in simulation on a PC. **Nothing below has run on a board, and nothing is approved for a chair.**

## Driving

| Part | Where | State |
|---|---|---|
| Joystick and radio receiver, parking brake, stop rules | ArduPilot fork `perotheia/ardupilot`, branch `ai64`, `c6f8327` | 175 simulator cases pass, reviewed. **Known fault:** arming the chair while a hand already holds the stick opens the brake after 0.3 s without a new grip. Fix, radio arming switch and more guarded parameters are written, not published |
| Joystick firmware (ESP32-C3) | chariot-firmware `0aa0769` | Unit tests pass, reviewed. Prototype stick, not calibrated |
| MAVLink link from Linux to the controller | chariot-vehicle | A reworked version passes its simulator suites. Not published: its time stamps must first match the receiver, which refuses its commands until then |
| Rules: when to go, wait, stop, hand over | chariot-intent | Run in small scenes and in SUMO. The rule "never on a car road by itself" is **not held yet**; the faults are listed in `behaviour/README.md` and are being fixed |
| Terrain map from the cameras | chariot-spatial | Under repair after a review. The lock keeps the older version |
| Objects around the chair | chariot-spatial, chariot-testing | Final test on drawn scenes is running |
| Motion planner and camera perception | prototype only | Not moved into these repositories yet |

## Board (BeagleBone AI-64)

| Part | State |
|---|---|
| Controller images | Build reproducibly. The `hil` image simulates the chair inside the firmware and has no motor code |
| Earlier board runs (prototype, November) | An older `hil` image booted, armed and drove its simulated chair. Exchange of simulated sensor data with Linux failed; the corrected tools were never tried |
| Never tested on the board | Real motor outputs, brakes, joystick, radio, IMU, GPS |

## Order of the next steps

1. Publish the receiver fix after its full tests and review.
2. Receiver, corrected link and measured geometry together in the PC simulator.
3. `hil` image on the board, motor power disconnected: start, loop time, the real link between Linux and the controller, a stop when Linux dies, stamps after a restart of the controller. It has no motor code, so it does not test the brake and stop rules.
4. Image with all guards on, wheels off the ground: brakes, directions, stop times, joystick, radio.
5. Measurements on the chair, without a person first: braking distance, true speed, outline with the casters across.

Steps 3 and 4 each need the owner's go.
