#!/usr/bin/env bash
# The simulation container (deploy/host-x86_64). scripts/run_sim.py calls it.
#   SIM_WORK=DIR scripts/sim-container.sh up               build the image, start the container
#   SIM_WORK=DIR scripts/sim-container.sh exec COMMAND...  run in it, as the calling user
#   SIM_WORK=DIR scripts/sim-container.sh down             remove the container (DIR and the image stay)
# DIR is shared with the container at the same path. CPUSET=0-4 limits it to those cores. SIM_NAME names it, otherwise
# the name comes from DIR; SIM_ARGS are more arguments for `docker run`, for example another folder to share.
set -euo pipefail
: "${SIM_WORK:?the work directory}"
here=$(cd "$(dirname "${BASH_SOURCE[0]}")/../deploy/host-x86_64" && pwd)
name=${SIM_NAME:-chariot-sim-$(printf %s "$SIM_WORK" | sha256sum | cut -c1-8)}
image=chariot-sim-host:$(cat "$here"/{Dockerfile,bazel,sitl-venv.lock} | sha256sum | cut -c1-12)-$(id -u)
case ${1:-} in
up)
    docker image inspect "$image" > /dev/null 2>&1 ||
        docker build -q ${SIM_BUILD_NETWORK:+--network "$SIM_BUILD_NETWORK"} --build-arg UID="$(id -u)" -t "$image" "$here" > /dev/null
    have=$(docker container inspect -f '{{.Config.Image}}' "$name" 2> /dev/null || true)
    case $have in
    "$image") docker start "$name" > /dev/null; exit 0 ;;
    chariot-sim-host:*) docker rm -f "$name" > /dev/null ;;     # made from an older recipe
    ?*) echo "$name is another container ($have)" >&2; exit 2 ;;
    esac
    docker run -d --init --name "$name" ${CPUSET:+--cpuset-cpus "$CPUSET"} ${SIM_ARGS:-} \
        -v "$SIM_WORK:$SIM_WORK" -e SIM_WORK="$SIM_WORK" -e USER=sim "$image" sleep infinity > /dev/null ;;
exec) shift; exec docker exec -i "$name" "$@" ;;
down) docker rm -f "$name" > /dev/null 2>&1 || true ;;
*) sed -n '2,/^set /{/^set /!p}' "$0" >&2; exit 2 ;;
esac
