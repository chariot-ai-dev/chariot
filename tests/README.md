# tests

lock, address, config and composition validation on a clean checkout.

`chair/run_chair.sh`: the chair's processes under the Theia supervisor, in a container with a network of its own. Five tests:

| Test | What |
|---|---|
| `signals` | the signal service alone: answers, limits, restart after `kill -9`. The test plays the connector |
| `rights` | the chair's processes hold no capability, and the check after an update sees the connector's port |
| `drive` | all processes against ArduRover's simulator with the chair model, the map and the tracks of a drawn world, and a stand-in for rules and planner: a way and its end, what it drives by silent or gone, each process killed while it drives, one that dies again and again, the supervisor stopped and killed, another order of starts |
| `perception` | the chair's own perception without cameras and accelerator: it runs, says what is missing, the chair stands, and the rules name the reason. Killed a fourth time it stays away and the others live on |
| `product` | the chair's own rules, planner and guard in drawn worlds, with and without people, from a wish to the goal. The drawn world is map and tracks: nothing here was seen by a camera |
