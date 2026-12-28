#!/bin/sh
# Clone every source of a profile at its locked commit into WORKSPACE/<id> (ADR-006 check-checkout).
# Usage: scripts/clone-lock.sh WORKSPACE [PROFILE]. Private remotes need git credentials
# (CI: an x-access-token in GIT_CONFIG via CHARIOT_READ_TOKEN); none are written to disk here.
set -eu
WS=$1; PROFILE=${2:-}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
mkdir -p "$WS"
python3 - "$ROOT" "$PROFILE" <<'PY' | while read -r id remote sha subs; do
import json, sys, yaml, os
root, prof = sys.argv[1], sys.argv[2]
lock = json.load(open(os.path.join(root, "manifests/sources.lock.json")))
ids = None
if prof:
    ids = set(yaml.safe_load(open(os.path.join(root, "manifests/profiles", prof + ".yaml")))["sources"])
for s in lock["sources"]:
    if ids is None or s["id"] in ids:
        print(s["id"], s["remote"], s["sha"], "1" if s.get("init_submodules") else "0")
PY
  d="$WS/$id"
  git init -q "$d"
  git -C "$d" fetch -q --depth=1 "$remote" "$sha"
  git -C "$d" checkout -q --detach FETCH_HEAD
  if [ "$subs" = 1 ]; then git -C "$d" submodule update -q --init --recursive; fi
  echo "cloned $id at $(git -C "$d" rev-parse HEAD)"
done
