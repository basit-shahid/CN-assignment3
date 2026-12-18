#!/usr/bin/env bash
# Run one command inside a private, unprivileged copy of the E6 namespace lab.
# No sudo is needed and nothing is reachable from outside: the outer network
# namespace starts with only loopback, so there is no uplink to leak onto.
#   bash labnet/run_lab.sh python3 -m experiments.lab.e6_hetero
set -euo pipefail
cd "$(dirname "$0")/.."
exec unshare --user --map-root-user --net --mount bash -c '
    set -e
    mount -t tmpfs none /run
    ulimit -n 65536
    ip link set lo up
    bash labnet/e6_namespaces.sh create > /dev/null
    "$@"
' lab "$@"
