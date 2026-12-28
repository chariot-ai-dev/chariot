# scripts

`lock.py`: the source-lock tool ([ADR-006](https://github.com/chariot-ai-dev/chariot-docs/blob/main/adr/ADR-006-source-lock-schema.md)). It needs `pyyaml` and `jsonschema`.

| Command | What it checks or writes |
|---|---|
| `lock.py validate [--online] [--profile P]` | schema, unique ids, credential-free remotes, profile closure, one provider per module per profile, allowlist DAG; `--online`: each SHA exists and is on a branch or tag of its remote |
| `lock.py generate [--check]` | writes `lock.MODULE.bazel` (one `git_override` per module, one `http_archive`/`http_file` per Bazel artefact), deterministic; `--check` fails if stale |
| `lock.py check-checkout --workspace DIR` | `DIR/<id>` at the locked commit, clean, no submodules in chariot repos, matching `.bazelversion`, declared `bazel_dep`s allowlisted, no tracked `local_path_override` |
| `lock.py edges [--profile P] [--query FILE]` | every actual direct cross-repo edge (from `bazel query`) allowlisted at target level; repository cycles; forbidden reach (production to workbench, testing or learning) |
| `lock.py dev-flags --dev ID=PATH` | `--override_module` lines for an untracked `.bazelrc.user`; developer builds are never evidence |

Baseline builds use `--lockfile_mode=error` (`.bazelrc`), so the tracked `MODULE.bazel.lock` pins registry content and drift fails on a cold cache. Baseline mode accepts only `https://` registries: Bazel records no hashes for `file://` ones. Tests: `python3 -m unittest discover -s tests`, plus `CHARIOT_BAZEL_TESTS=1` for the Bazel end-to-end cases.
