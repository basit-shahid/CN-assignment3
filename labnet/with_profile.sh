#!/usr/bin/env bash
# Run one loopback workload under a temporary netem profile, then clean up.
set -Eeuo pipefail

if [[ $# -lt 3 || "$2" != "--" ]]; then
    echo "Usage: $0 campus|broadband|mobile -- COMMAND [ARG...]" >&2
    exit 2
fi

PROFILE="$1"
shift 2
case "$PROFILE" in
    campus) PROFILE_ARGS=(delay 2ms rate 100mbit) ;;
    broadband) PROFILE_ARGS=(delay 15ms loss 0.1% rate 10mbit) ;;
    mobile) PROFILE_ARGS=(delay 60ms 20ms distribution normal loss 2% rate 2mbit) ;;
    *) echo "Unknown profile: $PROFILE" >&2; exit 2 ;;
esac

if ! command -v tc >/dev/null 2>&1; then
    echo "tc is required; install the Ubuntu iproute2 package first." >&2
    exit 1
fi

if ! tc qdisc show dev lo | grep -q 'qdisc noqueue .* root'; then
    echo "Refusing to replace an existing loopback root qdisc." >&2
    echo "Inspect with: sudo tc qdisc show dev lo" >&2
    exit 1
fi

qdisc_added=0
cleanup() {
    status=$?
    if [[ "$qdisc_added" -eq 1 ]]; then
        sudo tc qdisc del dev lo root || true
        qdisc_added=0
    fi
    exit "$status"
}
trap cleanup EXIT INT TERM

sudo tc qdisc add dev lo root netem "${PROFILE_ARGS[@]}"
qdisc_added=1
sudo tc qdisc show dev lo
"$@"
