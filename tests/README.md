# tests

lock, address, config and composition validation on a clean checkout.

`chair/run_chair.sh`: the chair's processes under the Theia supervisor, in a container with a network of its own. Two tests:

| Test | What |
|---|---|
| `signals` | the signal service alone: answers, limits, restart after `kill -9`. The test plays the connector |
| `drive` | all processes against ArduRover's simulator with the chair model: a path and its end, each process killed while it drives, one that dies again and again, the supervisor stopped and killed, another order of starts |
