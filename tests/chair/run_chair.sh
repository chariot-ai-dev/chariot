#!/usr/bin/env bash
# run_chair.sh: the chair's processes (system/chair, rig `sim`) under the real Theia supervisor, in a container of its own. The
# container has its own network, so its TIPC names never meet another stack on this host. Exit status: the tests'.
# The supervisor has the file capabilities that theia-runtime gives it on a target. So that no such file ever lies on the host's disk,
# install/ is the container's own memory; the logs are copied out.
#   tests/chair/run_chair.sh [rights] [signals] [drive] [perception] [product] [--keep]    without a name: all.  --keep: leave the container running
#     rights    the chair's processes hold no capability, and the check after an update sees the connector's port (rights_probe.py)
#     signals   the lamps and sounds alone: the test plays the connector (signals_probe.py)
#     drive     all processes against ArduRover's simulator, a path, and what happens when each one is killed (drive_probe.py)
#     perception  the chair's own perception without cameras and accelerator: it runs, says so, and the chair stands and says why (perception_probe.py)
#     product   the chair's own rules, planner and guard in drawn worlds, with and without people (product_probe.py)
# Required; every path must be the same inside the container: it gets SIM_WORK, the rest is for SIM_ARGS ("-v DIR:DIR:ro").
#   SIM_WORK    the work directory; logs go to $SIM_WORK/run/chair, and this checkout must be below it
#   THEIA_ROOT  a Theia checkout at the commit of the lock with its environment (env.sh, .venv with artheia[probe])
#   CONTRACTS VEHICLE MOTION PERCEPTION INTENT   chariot-contracts, -vehicle, -motion, -perception and -intent at the commits of the lock. Or other ones, with an
#               untracked .bazelrc.user here (scripts/lock.py dev-flags)
#   ARDUPILOT   for `drive`: the ArduPilot checkout of the lock with build/sitl/bin/ardurover, built in this container
#               (scripts/run_sim.py does that)
#   SITL_CHAIR  ardurover built from ARDUPILOT for its board `sitl_chair`: the chair's motor bridge, brake and stick on simulated pins.
#               `product` needs it, for the rules want to hear a stick; `drive` goes without it, too.
#               Then the test is the radio, too: its switch opens the parking brake before each drive
# Optional: what scripts/sim-container.sh takes (SIM_NAME, SIM_ARGS, CPUSET)
set -uo pipefail
WS="$(cd "$(dirname "$0")/../.." && pwd)"
: "${SIM_WORK:?}" "${THEIA_ROOT:?}" "${CONTRACTS:?}" "${VEHICLE:?}" "${MOTION:?}" "${PERCEPTION:?}" "${INTENT:?}"
KEEP=0; TESTS=()
for a in "$@"; do case "$a" in --keep) KEEP=1 ;; rights | signals | drive | perception | product) TESTS+=("$a") ;; *) sed -n 2,26p "$0"; exit 2 ;; esac; done
[ ${#TESTS[@]} -gt 0 ] || TESTS=(rights signals drive perception product)
case " ${TESTS[*]} " in *" drive "* | *" perception "* | *" product "*) : "${ARDUPILOT:?}"; [ -x "${SITL_CHAIR:-$ARDUPILOT/build/sitl/bin/ardurover}" ] || { echo "no simulator in $ARDUPILOT" >&2; exit 2; } ;; esac
export SIM_WORK SIM_NAME="${SIM_NAME:-chariot-chair-test}"
RUN="$SIM_WORK/run/chair"; mkdir -p "$RUN"
CTR="$WS/scripts/sim-container.sh"
# Theia has a .bazelversion of its own; the master's Bazel builds it.
cin() { "$CTR" exec env USE_BAZEL_VERSION="$(cat "$WS/.bazelversion")" CONTRACTS="$CONTRACTS" VEHICLE="$VEHICLE" MOTION="$MOTION" PERCEPTION="$PERCEPTION" INTENT="$INTENT" \
        ARDUPILOT="${ARDUPILOT:-}" SITL_CHAIR="${SITL_CHAIR:-}" WORLDS="${WORLDS:-sidewalk:0:1:90 with:0.1:1:150}" RUN="$RUN" bash -c "cd '$WS' && source '$THEIA_ROOT/env.sh' > /dev/null 2>&1; $1"; }

# What a supervisor of a target may hold must be allowed in the container; both reach no further than its own network and CPUSET.
mkdir -p "$WS/install"
export SIM_ARGS="${SIM_ARGS:-} --cap-add SYS_NICE --cap-add NET_ADMIN --tmpfs $WS/install:exec,suid,mode=1777"
"$CTR" up || exit 2
[ "$(docker inspect -f '{{.HostConfig.NetworkMode}}' "$SIM_NAME")" != host ] || { echo "$SIM_NAME shares the host's network" >&2; exit 2; }
# As the postinst of theia-runtime: cap_sys_nice,cap_net_admin,cap_setuid,cap_setgid,cap_kill+eip (the image has no setcap).
target_caps() {
    docker exec -i -u 0 "$SIM_NAME" python3 - "$WS/install/central/supervisor" <<'PY'
import os, struct, sys
if os.stat(sys.argv[1]).st_dev == os.stat("/").st_dev or not os.path.ismount(os.path.dirname(os.path.dirname(sys.argv[1]))):
    sys.exit("install/ is not the container's own: remove the container and start again")
caps = sum(1 << c for c in (23, 12, 7, 6, 5))
os.setxattr(sys.argv[1], "security.capability", struct.pack("<5I", 0x02000001, caps, caps, 0, 0))
PY
}
cleanup() {
    cin 'theia stop; pkill -x ardurover' > "$RUN/stop.log" 2>&1
    if [ "$KEEP" = 0 ]; then "$CTR" down; fi
    echo "logs: $RUN"
}
trap cleanup EXIT
"$WS/scripts/gen_system.sh" "$CONTRACTS" "$VEHICLE" "$MOTION" "$PERCEPTION" "$INTENT" --links || exit 2
RC=0
for t in "${TESTS[@]}"; do
    echo "---- $t"
    cin "theia stop > /dev/null 2>&1; export CHAIR_EYES=$([ "$t" != perception ] || echo product) CHAIR_DRIVER=$([ "$t" = product ] || [ "$t" = perception ] || echo test) CHAIR_WORLD=field; theia manifest sim && theia install sim --machine central && python3 scripts/package_files.py '$PERCEPTION' install/central/releases/local" > "$RUN/$t-install.log" 2>&1 ||
        { tail -30 "$RUN/$t-install.log"; exit 2; }
    target_caps || exit 2
    cin ': > install/central/supervisor.log; rm -f /tmp/theia/*.log; python3 -u tests/chair/'"$t"'_probe.py' 2>&1 | tee "$RUN/$t.log"
    [ "${PIPESTATUS[0]}" = 0 ] || { RC=1; cin 'tail -40 install/central/supervisor.log'; }
    cin 'theia stop; for f in install/central/supervisor.log /tmp/theia/*.log; do cp "$f" "$RUN/'"$t"'-$(basename "$f")"; done' > "$RUN/stop.log" 2>&1
done
exit "$RC"
