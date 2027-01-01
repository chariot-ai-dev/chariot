# chariot

Chariot master: integration, source lock, system compositions, profiles, deploy.

| | |
|---|---|
| Boundary | Master integration |
| Governing docs | [CH-ARC-002-platform-and-repositories](https://github.com/chariot-ai-dev/chariot-docs/blob/main/architecture/CH-ARC-002-platform-and-repositories.md), [CH-DEP-001-deployment-topology](https://github.com/chariot-ai-dev/chariot-docs/blob/main/deployment/CH-DEP-001-deployment-topology.md), [CH-IF-001-interface-baseline](https://github.com/chariot-ai-dev/chariot-docs/blob/main/interfaces/CH-IF-001-interface-baseline.md) |
| Layout decision | [ADR-005](https://github.com/chariot-ai-dev/chariot-docs/blob/main/adr/ADR-005-repository-layout-and-locks.md), [CH-ARC-002](https://github.com/chariot-ai-dev/chariot-docs/blob/main/architecture/CH-ARC-002-platform-and-repositories.md) |
| Prototype provenance | chariot_ws manifest/system/tools; Accept5Rig, WcRig, WcGridRig compositions |
| Status | Pre-release [v0.1.0-sim](releases/v0.1.0-sim.md): the prototype is moved here and can be tested in the simulator. Current state: [STATUS.md](STATUS.md) |

## Layout

| Path | Purpose |
|---|---|
| `manifests/` | sources.lock.json (canonical source graph, full SHAs, generates the Bazel resolution), dependencies.yaml (approved library edges, a DAG), addresses.yaml (TIPC numbers and node ids, one owner each) |
| `manifests/profiles/` | v1-carla, v1-control, v2-recorder, v3-chair: the selected component, model, calibration and firmware artefacts plus scoped overrides |
| `system/` | system.art and every deployable system composition ([system](system/README.md)); `apps/`, `proto/` and `manifest/` are generated from it |
| `deploy/` | per-target machine layers: host-x86_64, ai64-a72 |
| `config/` | profile overrides only; effective configs are generated from the owners' baselines (firmware params, device geometry) and hashed |
| `scripts/` | doctor, bootstrap, lock-to-Bazel generation, ci, run-v1 |
| `tests/` | lock, address, config and composition validation on a clean checkout |

## Rules

- Depends only on `chariot-contracts`, the pinned platform (Theia/Artheia), and libraries approved in `chariot/manifests/dependencies.yaml`. No production dependency on chariot-workbench, chariot-testing or chariot-learning.
- System compositions live in the `chariot` master, not here.
- No binaries, model weights, datasets or key material in Git: artefacts are referenced by id and hash.
