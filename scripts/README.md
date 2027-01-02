# scripts

`lock.py`: the source-lock tool ([ADR-006](https://github.com/chariot-ai-dev/chariot-docs/blob/main/adr/ADR-006-source-lock-schema.md)). It needs `pyyaml` and `jsonschema`.

| Command | What it checks or writes |
|---|---|
| `lock.py validate [--online] [--profile P]` | schema, unique ids, credential-free remotes, profile closure, one provider per module per profile, allowlist DAG; `--online`: each SHA exists and is on a branch or tag of its remote |
| `lock.py generate [--check] [--profile P] [--out F]` | writes `lock.MODULE.bazel` for one selection (one `git_override` per selected module, one `http_archive`/`http_file` per selected Bazel artefact), deterministic. Without `--profile`, the whole lock must have one provider per module. `--check` fails if stale. |
| `lock.py check-checkout --workspace DIR [--profile P [--source ID]...]` | `DIR/<id>` at the locked commit, clean, no submodules in chariot repos, matching `.bazelversion` (components; a platform's own is recorded as a note), submodules equal to the `gitlinks` inventory (for an external source, each nested commit and remote, recursively), declared `bazel_dep`s allowlisted, no tracked `local_path_override` |
| `lock.py check-inputs --firmware DIR` | the locked chariot-firmware's `build/inputs.lock` against this lock (see below); `DIR` is any clone that has the locked commit. `check-checkout` runs the same check when chariot-firmware is selected |
| `lock.py check-inputs --intent DIR` | the same for the locked chariot-intent's `behaviour/world/*.pin` |
| `lock.py check-inputs --workbench DIR` | the locked chariot-workbench's `sumo/sources.pin` and `sumo/sumo.txt`; an older commit is a NOTE, not a failure (see below) |
| `lock.py edges --profile P [--scope ROOT] [--query FILE [--kinds FILE]]` | the **configured** graph (`bazel cquery deps(<roots>)`) of the profile's `edge_roots`, or of `--scope`. It FAILS when the graph is empty, misses a root, or reaches no node of a selected source, and prints the node, edge and cross-source counts. Every direct cross-repo edge must be allowlisted at target level, and its target must be of the entry's kind (`pure-library`: a `cc_library`); a saved graph (`--query`) needs its `--output=label_kind` text (`--kinds`) for that; it also checks repository cycles and forbidden reach (production to workbench, testing or learning). With no roots it is BLOCKED: an unscoped `//...` of the master checks nothing |
| `lock.py dev-flags --dev ID=PATH` | `--override_module` lines for an untracked `.bazelrc.user`; developer builds are never evidence |

Baseline builds use `--lockfile_mode=error` (`.bazelrc`), so the tracked `MODULE.bazel.lock` pins registry content and drift fails on a cold cache. Baseline mode accepts only `https://` registries: Bazel records no hashes for `file://` ones. Tests: `python3 -m unittest discover -s tests`, plus `CHARIOT_BAZEL_TESTS=1` for the Bazel end-to-end cases.

`release.py` sets pins and prints a release's manifest ([releases](../releases/README.md)). `run_sim.py WORKDIR` builds and runs one simulator check in the container of `deploy/host-x86_64`.

`gen_system.sh CONTRACTS VEHICLE MOTION PERCEPTION INTENT` generates the processes and the manifest from the compositions in [system](../system/README.md).

`clone-lock.sh WORKSPACE [PROFILE [SOURCE...]]` clones each selected source at its locked commit (with submodules where `init_submodules`; for an external source those its inventory requires) for `check-checkout`. Every remote is public, so it needs no credentials. CI clones all sources once and runs `check-checkout` for every profile.

An **external** source is a third-party fork the project pins but does not own. It is no platform: only the sources in its `consumers` may depend on it, not the master either, and a profile that selects it must also select a consumer. It may carry submodules, each with its commit and remote:

```json
{
  "id": "somefork", "role": "external", "consumers": ["chariot-firmware"],
  "remote": "https://github.com/org/somefork.git", "sha": "<40 hex>", "license_review": "pending",
  "init_submodules": true,
  "gitlinks": {
    "modules/lib": {"sha": "<40 hex>", "remote": "https://github.com/org/lib.git"},
    "modules/unused": {"sha": "<40 hex>", "remote": "https://github.com/org/unused.git", "absent": "why it must not be there"}
  }
}
```

The inventory is recursive and complete. An entry with `absent` (a reason) must not be checked out, and its own submodules are not listed; every other entry must be. `clone-lock.sh` initialises only the others. `only_for` names the consumers that need a submodule when not all do: it may be missing when none of them is selected, and the firmware's `inputs.lock` lists it only if chariot-firmware is named.

### Firmware pins

chariot-firmware builds without the master, from its own `build/inputs.lock`. Its `git` rows and the external sources whose consumer is chariot-firmware must name the same remotes, commits and required submodules; one more or one less on either side fails. The build container (`image`) and the Zephyr tag (`tag`) are pinned only in `inputs.lock`: this lock has no entry for them, and the check prints them as a NOTE.

CI runs this in the `checkout` job.

To move a pin (an ArduPilot commit, for example):

1. In chariot-firmware: change the row in `build/inputs.lock`, build, commit and push. The fork's commit must be pushed too.
2. Here, in `manifests/sources.lock.json`: set `sha` of `ardupilot` and of `chariot-firmware`. A change in chariot-firmware alone needs only its own `sha`.
3. `lock.py check-inputs --firmware <clone>`: names every row that still differs.
4. `clone-lock.sh <new directory> firmware-scope`, then `lock.py check-checkout --workspace <that directory> --profile firmware-scope`: names every gitlink that moved. Correct it in `gitlinks`, and in `inputs.lock` if it is a required one.
5. `lock.py validate --online` and `lock.py generate --check`. The generated Bazel files do not change: these sources have no Bazel module.

### Behaviour pins

chariot-intent's `behaviour/check.sh` fetches the Metis sources without the master, from its own `behaviour/world/*.pin`. Those pins and the external sources whose consumer is chariot-intent must name the same commits; one more or one less on either side fails. The pin files name repositories, not remotes, so the remote is not compared. To move a pin: change it in chariot-intent, pass its `check.sh`, commit and push; here, set `sha` of that source and of `chariot-intent` together, then run `lock.py check-inputs --intent <clone>` and `check-checkout --profile intent-scope`.

### Bench pins

chariot-workbench's `sumo/check.sh` fetches its inputs without the master, from `sumo/sources.pin` and `sumo/sumo.txt`. A bench may stay at older commits on purpose, so a commit that differs from this lock is printed as a NOTE and passes: the bench's results are then of its own pins, not of this lock. Its pin of the master itself is always a NOTE, because a bench cannot name the commit that pins it. These fail: a line that is not a repository and a commit, a repository the profile does not select, and a SUMO other than the `eclipse-sumo` artifact, which only the bench uses.

### Profile classes

Every profile in `manifests/profiles/` states its `class`; a missing or unknown one fails, in `validate` and in every command that takes `--profile`.

| Class | For | Rule |
|---|---|---|
| `product` | what runs on the chair, or is generated into what runs there | selects no source or artefact whose role is test-only: `workbench`, `verification` or `learning` (`forbid_reach.to_roles` in `dependencies.yaml`) |
| `scope` | a test bench or tool; nothing it selects ships | no such rule |

A `scope` profile with `simulates: P` takes all sources, artefacts and `edge_roots` of the product profile `P` and lists only
what it adds. An addition that is not test-only fails, so a product part cannot be used in a simulation without being in the
product: `v1-control-sim` simulates `v1-control`.

If in doubt, use `product`. The class says what a profile is for, not that it is ready: a `product` profile is no release and no approval.

`edges` applies the rule to the graph too: a product graph that reaches a test-only artefact, or any lock module the profile does not select, fails. It covers only what Bazel builds. chariot-firmware and chariot-intent build outside Bazel; for them `check-inputs` requires that every pinned git input belongs to a selected source.

One selection drives everything. `generate`, `check-checkout` and `edges` all use the same profile's sources and their unique module providers. An edge whose endpoint is a lock module outside the selection fails.

`status: baseline` is BLOCKED, never passed, while any coverage is unproven:
- a profile without a reviewed resolution snapshot (which must be the enforced `MODULE.bazel.lock`);
- a source that fetches submodules without a `gitlinks` inventory;
- a `script` or `oci` artefact that a `product` profile selects: its verifier is not implemented yet.

`geometry.py`: the chair geometry's derivatives ([config/geometry](../config/README.md)). It needs `pyyaml`.

| Command | What it checks or writes |
|---|---|
| `geometry.py generate --device DIR [--check]` | writes `config/geometry/` from the locked chariot-device commit, read as a git object from `DIR`; `--check` fails if stale |
| `geometry.py verify` | offline: the files match their manifest, the manifest matches the lock |
| `geometry.py check ardupilot --tree DIR [--rev SHA]` | the fork's simulated chair against the generated values; `--rev` reads a commit without a checkout |
| `geometry.py check chariot_ws --tree DIR` | the prototype workspace's plant file, camera rigs and WcTraj footprint defaults |

A missing file or value is drift, not a skip. The checks read strictly:

- **Camera lists** must have the generated names in the generated order: their readers take them by position.
- **The CARLA bicycle exercise's camera mount** (`rig_carla.json` and the HIL firmware's `sim_state.c`) is one unit. Each
  file must hold all of the recorded mount. It is printed as `KNOWN`; one value moved to the chair's mount is drift.
- **JSON** with `NaN`, `Infinity` or a key given twice is refused.

`generate` refuses a source with a number that is not finite, a point without exactly three coordinates, a length that is
not positive or a key given twice. It also refuses a safety limit that is not outside the measured outline plus its
uncertainty, one that a caster reaches past, or limits that contradict each other. The manifest's `status` says how each value is known. A value listed under `derived` is
never surer than the weakest one it rests on, and `assumptions` names measured values whose error can exceed
`uncertainty_m`.
