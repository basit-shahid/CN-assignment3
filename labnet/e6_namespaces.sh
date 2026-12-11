#!/usr/bin/env bash
# Build an isolated Linux network-namespace lab for heterogeneous E6 clients.
set -Eeuo pipefail

ACTION="${1:-}"
BRIDGE="e6br0"
SERVER_NS="e6-server"
SERVER_HOST_IF="e6srv0"
MARKER="/run/cn-assignment3-e6-lab"

usage() {
    echo "Usage: sudo bash labnet/e6_namespaces.sh create|status|delete" >&2
}

delete_resources() {
    for namespace in "$SERVER_NS" "e6-campus" "e6-broadband" "e6-mobile"; do
        ip netns del "$namespace" 2>/dev/null || true
    done
    for interface in "$SERVER_HOST_IF" e6camp0 e6broad0 e6mob0; do
        ip link del dev "$interface" 2>/dev/null || true
    done
    ip link del dev "$BRIDGE" 2>/dev/null || true
}

show_status() {
    ip -d link show dev "$BRIDGE" 2>/dev/null || true
    ip netns list
    for namespace in "$SERVER_NS" "e6-campus" "e6-broadband" "e6-mobile"; do
        if ip netns list | awk '{print $1}' | grep -Fxq "$namespace"; then
            echo "--- $namespace ---"
            ip -n "$namespace" -brief address
            ip -n "$namespace" route
            ip -n "$namespace" -o link show dev eth0
            ip netns exec "$namespace" tc qdisc show dev eth0
        fi
    done
}

if [[ "$ACTION" == "status" ]]; then
    show_status
    exit 0
fi

if [[ "$ACTION" == "delete" ]]; then
    if [[ "$EUID" -ne 0 ]]; then
        echo "Run delete with sudo so the isolated lab can be removed." >&2
        exit 1
    fi
    if [[ ! -f "$MARKER" ]]; then
        echo "E6 ownership marker is absent; refusing to delete fixed-name resources." >&2
        exit 1
    fi
    delete_resources
    rm -f -- "$MARKER"
    echo "Removed E6 namespaces and bridge, if present."
    exit 0
fi

if [[ "$ACTION" != "create" ]]; then
    usage
    exit 2
fi
if [[ "$EUID" -ne 0 ]]; then
    echo "Run create with sudo; it needs network-namespace and tc privileges." >&2
    exit 1
fi
for command_name in ip tc; do
    if ! command -v "$command_name" >/dev/null 2>&1; then
        echo "Required command is missing: $command_name" >&2
        exit 1
    fi
done

for name in "$BRIDGE" "$SERVER_HOST_IF" e6camp0 e6broad0 e6mob0; do
    if ip link show dev "$name" >/dev/null 2>&1; then
        echo "Refusing to replace existing interface: $name" >&2
        exit 1
    fi
done
for name in "$SERVER_NS" "e6-campus" "e6-broadband" "e6-mobile"; do
    if ip netns list | awk '{print $1}' | grep -Fxq "$name"; then
        echo "Refusing to replace existing namespace: $name" >&2
        exit 1
    fi
done
if [[ -e "$MARKER" ]]; then
    echo "E6 ownership marker already exists; inspect the lab before continuing." >&2
    exit 1
fi

created=1
cleanup_failed_create() {
    status=$?
    if [[ "$created" -eq 1 && "$status" -ne 0 ]]; then
        echo "Setup did not finish; removing only the E6 lab resources." >&2
        delete_resources
        rm -f -- "$MARKER"
    fi
}
trap cleanup_failed_create EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
printf 'CN assignment 3 isolated E6 namespaces\n' > "$MARKER"

ip link add name "$BRIDGE" type bridge
ip link set dev "$BRIDGE" up
for name in "$SERVER_NS" "e6-campus" "e6-broadband" "e6-mobile"; do
    ip netns add "$name"
    ip -n "$name" link set lo up
done

make_link() {
    namespace="$1"
    host_interface="$2"
    address="$3"
    ip link add "$host_interface" type veth peer name eth0 netns "$namespace"
    ip link set dev "$host_interface" master "$BRIDGE"
    ip link set dev "$host_interface" up
    ip -n "$namespace" address add "$address/24" dev eth0
    ip -n "$namespace" link set eth0 up
}

make_link "$SERVER_NS" "$SERVER_HOST_IF" 10.77.0.1
make_link e6-campus e6camp0 10.77.0.2
make_link e6-broadband e6broad0 10.77.0.3
make_link e6-mobile e6mob0 10.77.0.4

shape_both_directions() {
    namespace="$1"
    host_interface="$2"
    shift 2
    tc qdisc add dev "$host_interface" root netem "$@"
    ip netns exec "$namespace" tc qdisc add dev eth0 root netem "$@"
}

# Delay is split across both directions to approximate the profile RTTs.
shape_both_directions e6-campus e6camp0 delay 1ms loss 0% rate 100mbit
shape_both_directions e6-broadband e6broad0 \
    delay 7.5ms loss 0.1% rate 10mbit
shape_both_directions e6-mobile e6mob0 \
    delay 30ms 10ms distribution normal loss 2% rate 2mbit

created=0
trap - EXIT INT TERM
echo "E6 lab created with no external interface or default route."
show_status
echo "Server address: 10.77.0.1"
echo "Delete when finished: sudo bash labnet/e6_namespaces.sh delete"
