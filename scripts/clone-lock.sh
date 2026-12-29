#!/bin/sh
# Clone every source of a profile at its locked commit into WORKSPACE/<id> (ADR-006 check-checkout).
# Usage: scripts/clone-lock.sh WORKSPACE [PROFILE [SOURCE...]]. Every remote is public: no credentials are needed.
set -eu
WS=$1; PROFILE=${2:-}
[ $# -lt 2 ] || shift; shift
ROOT=$(cd "$(dirname "$0")/.." && pwd)
mkdir -p "$WS"
# Theia names its submodules by ssh address, which needs a GitHub key. Read them over https, for this script only.
# Added after any settings the caller passes the same way.
n=${GIT_CONFIG_COUNT:-0}
export "GIT_CONFIG_KEY_$n=url.https://github.com/.insteadOf" "GIT_CONFIG_VALUE_$n=git@github.com:" GIT_CONFIG_COUNT=$((n + 1))
list=$(python3 - "$ROOT" "$PROFILE" "$@" <<'PY'
import os, sys
root, prof, only = sys.argv[1], sys.argv[2], set(sys.argv[3:])
sys.path.insert(0, os.path.join(root, "scripts"))
sys.dont_write_bytecode = True
import lock
mf = lock.Manifests(root)
ids = set(lock.Selection(mf, prof).sources if prof else mf.sources)
if only - ids:
    sys.exit("not in the selection: " + ", ".join(sorted(only - ids)))
for s in mf.lock["sources"]:
    if s["id"] in (only or ids):
        links = []
        if s["role"] == "external":
            # one parent:path per inventoried submodule, parents first, without the absent ones and those for others only
            for p in sorted(p for p, g in s.get("gitlinks", {}).items()
                            if "absent" not in g and ("only_for" not in g or set(g["only_for"]) & ids)):
                parent = max((q for q in s["gitlinks"] if p.startswith(q + "/")), key=len, default="")
                links.append("%s:%s" % (parent or ".", p[len(parent):].lstrip("/")))
        print(s["id"], s["remote"], s["sha"], "1" if s.get("init_submodules") and s["role"] != "external" else "0", *links)
PY
)
echo "$list" | while read -r id remote sha subs links; do
  d="$WS/$id"
  git init -q "$d"
  git -C "$d" fetch -q --depth=1 "$remote" "$sha"
  git -C "$d" checkout -q --detach FETCH_HEAD
  if [ "$subs" = 1 ]; then git -C "$d" submodule update -q --init --recursive; fi
  for l in $links; do git -C "$d/${l%%:*}" submodule update -q --init -- "${l#*:}" </dev/null; done
  echo "cloned $id at $(git -C "$d" rev-parse HEAD)"
done
