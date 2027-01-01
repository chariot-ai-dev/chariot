#!/usr/bin/env bash
# run_signals.sh: the process `signals` (system/chair) under the real Theia supervisor, in a container of its own. The
# container has its own network, so its TIPC names never meet another stack on this host. Exit status: the test's.
#   tests/signals/run_signals.sh [--keep]         --keep: leave the container running
# Required; every path must be the same inside the container: it gets SIM_WORK, the rest is for SIM_ARGS ("-v DIR:DIR:ro").
#   SIM_WORK    the work directory; logs go to $SIM_WORK/run/signals, and this checkout must be below it
#   THEIA_ROOT  a Theia checkout at the commit of the lock with its environment (env.sh, .venv with artheia[probe])
#   CONTRACTS   chariot-contracts, and VEHICLE chariot-vehicle, at the commits of the lock. Or other ones, with an
#               untracked .bazelrc.user here (scripts/lock.py dev-flags)
# Optional: what scripts/sim-container.sh takes (SIM_NAME, SIM_ARGS, CPUSET)
set -uo pipefail
WS="$(cd "$(dirname "$0")/../.." && pwd)"
: "${SIM_WORK:?}" "${THEIA_ROOT:?}" "${CONTRACTS:?}" "${VEHICLE:?}"
KEEP=0; case "${1:-}" in "") ;; --keep) KEEP=1 ;; *) sed -n 2,13p "$0"; exit 2 ;; esac
export SIM_WORK SIM_NAME="${SIM_NAME:-chariot-signals-test}"
RUN="$SIM_WORK/run/signals"; mkdir -p "$RUN"
CTR="$WS/scripts/sim-container.sh"
# Theia has a .bazelversion of its own; the master's Bazel builds it.
cin() { "$CTR" exec env USE_BAZEL_VERSION="$(cat "$WS/.bazelversion")" bash -c "cd '$WS' && source '$THEIA_ROOT/env.sh' > /dev/null 2>&1; $1"; }

"$CTR" up || exit 2
[ "$(docker inspect -f '{{.HostConfig.NetworkMode}}' "$SIM_NAME")" != host ] || { echo "$SIM_NAME shares the host's network" >&2; exit 2; }
RC=1
cleanup() {
    cin 'theia stop; cp install/central/supervisor.log /tmp/theia/signals.log '"'$RUN/'" > "$RUN/stop.log" 2>&1
    if [ "$KEEP" = 0 ]; then "$CTR" down; fi
    echo "logs: $RUN"
}
trap cleanup EXIT
"$WS/scripts/gen_system.sh" "$CONTRACTS" "$VEHICLE" --links || exit 2
cin 'theia stop > /dev/null 2>&1; theia manifest chair && theia install chair --machine central' > "$RUN/install.log" 2>&1 ||
    { tail -30 "$RUN/install.log"; exit 2; }
cin ': > install/central/supervisor.log; theia start central -d --no-seed' > "$RUN/start.log" 2>&1 || { cat "$RUN/start.log"; exit 2; }
cin "CONTRACTS='$CONTRACTS' python3 -u tests/signals/signals_probe.py" 2>&1 | tee "$RUN/test.log"
RC=${PIPESTATUS[0]}
[ "$RC" = 0 ] || cin 'tail -30 install/central/supervisor.log'
exit "$RC"
