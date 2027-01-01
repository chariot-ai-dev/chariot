#!/usr/bin/env bash
# gen_system.sh: the code artheia generates from system/chair/component.art: a main for each composition (apps/), its
# proto (proto/system/chair) and the supervisor's manifest (manifest/chair/manifest.py). The output is tracked.
#   scripts/gen_system.sh CONTRACTS VEHICLE MOTION [--links]     (checkouts of chariot-contracts, -vehicle, -motion)
# The checkouts must be at the commits of the lock. Their .art packages are linked into system/ (ignored by git): `theia`
# needs the links, too. --links: only make them. ARTHEIA overrides the command.
# apps/*/impl/BUILD.bazel and manifest/chair/executor.py are written once and then kept.
set -euo pipefail
[ $# -ge 3 ] || { sed -n 2,8p "$0"; exit 2; }
CONTRACTS="$(cd "$1" && pwd)"; VEHICLE="$(cd "$2" && pwd)"; MOTION="$(cd "$3" && pwd)"
cd "$(dirname "$0")/.."
link() { [ -e "$2" ] && [ ! -L "$2" ] && { echo "$2 exists and is not a link" >&2; exit 2; }; ln -sfn "$1" "$2"; }
link "$VEHICLE/system/vehicle" system/vehicle
link "$MOTION/system/wc" system/wc
for p in contracts mavlink signals spr; do link "$CONTRACTS/system/$p" "system/$p"; done
[ "${4:-}" = --links ] && exit 0
A=${ARTHEIA:-artheia}
$A check-addresses system/system.art
$A gen-fc system/chair/component.art --out apps --proto-out proto
$A gen-manifest system/chair/component.art manifest/chair/manifest.py
