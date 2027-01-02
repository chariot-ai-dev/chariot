#!/usr/bin/env bash
# gen_system.sh: the code artheia generates from system/chair/component.art: a main for each composition (apps/), its
# proto (proto/system/chair) and the supervisor's manifest (manifest/chair/manifest.py). The same for system/chairsim, and the
# node of system/chairworld (sim/chairworld/lib), both for tests only. The output is tracked.
#   scripts/gen_system.sh CONTRACTS VEHICLE MOTION PERCEPTION INTENT [--links]
# (checkouts of chariot-contracts, -vehicle, -motion, -perception, -intent)
# The checkouts must be at the commits of the lock. Their .art packages are linked into system/ (ignored by git): `theia`
# needs the links, too. --links: only make them. ARTHEIA overrides the command.
# apps/*/impl/BUILD.bazel, sim/chairworld/impl and manifest/*/executor.py are written once and then kept.
set -euo pipefail
[ $# -ge 5 ] || { sed -n 2,10p "$0"; exit 2; }
CONTRACTS="$(cd "$1" && pwd)"; VEHICLE="$(cd "$2" && pwd)"; MOTION="$(cd "$3" && pwd)"; PERCEPTION="$(cd "$4" && pwd)"; INTENT="$(cd "$5" && pwd)"
cd "$(dirname "$0")/.."
link() { [ -e "$2" ] && [ ! -L "$2" ] && { echo "$2 exists and is not a link" >&2; exit 2; }; ln -sfn "$1" "$2"; }
link "$VEHICLE/system/vehicle" system/vehicle
for p in wc guard planner; do link "$MOTION/system/$p" "system/$p"; done
for p in contracts drive mavlink signals spr; do link "$CONTRACTS/system/$p" "system/$p"; done
for p in camingest meteor groundmap; do link "$PERCEPTION/system/$p" "system/$p"; done
link "$INTENT/system/rules" system/rules
[ "${6:-}" = --links ] && exit 0
A=${ARTHEIA:-artheia}
$A check-addresses system/system.art
$A gen-fc system/chair/component.art --out apps --proto-out proto
$A gen-manifest system/chair/component.art manifest/chair/manifest.py
$A gen-fc-lib system/chairworld/package.art --out sim/chairworld --proto-out proto --ns ara::chairworld
$A gen-fc system/chairsim/component.art --out apps --proto-out proto
$A gen-manifest system/chairsim/component.art manifest/chairsim/manifest.py
# The generator looks for an imported node in src/lib and src/impl of its repository. A repository with several packages has them elsewhere.
elsewhere() {       # PACKAGE FOLDER NODE...
    local package=$1 folder=$2; shift 2
    sed -i "s|//src/lib:${package}_lib|//$folder/lib:${package}_lib|; s|//src/impl:${package}_impl|//$folder/impl:${package}_impl|" apps/*/main/BUILD.bazel
    for n in "$@"; do sed -i "s|\"src/lib/$n.hh\"|\"$folder/lib/$n.hh\"|" apps/*/main/main.cc; done
}
elsewhere guard src/guard ChairGuard
elsewhere planner src/planner ChairPlanner
elsewhere rules src/rules ChairRules
elsewhere camingest camingest CamCtrl CamSource
elsewhere meteor meteor SprMeteor
elsewhere groundmap groundmap GroundMapper
elsewhere chairworld sim/chairworld ChairWorld
