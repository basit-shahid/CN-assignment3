#!/usr/bin/env bash
# Capture Linux environment details and safely probe loopback netem support.
set -u

OUT_FILE="${1:-docs/environment-output.txt}"
mkdir -p "$(dirname "$OUT_FILE")"
exec > >(tee "$OUT_FILE") 2>&1

qdisc_added=0
cleanup() {
    if [[ "$qdisc_added" -eq 1 ]]; then
        sudo tc qdisc del dev lo root || true
        qdisc_added=0
    fi
}
trap cleanup EXIT INT TERM

run_check() {
    printf '\n$'
    printf ' %q' "$@"
    printf '\n'
    "$@"
    status=$?
    if [[ "$status" -ne 0 ]]; then
        printf '[command exit status: %s]\n' "$status"
    fi
}

printf 'Collected: '
date -Is
printf 'Hostname: '
hostname
run_check lsb_release -a
run_check python3 --version
run_check uname -r
run_check uname -a
run_check nproc
run_check free -h
printf '\n$ ulimit -n\n'
ulimit -n
run_check ss -s
run_check nstat -az
run_check tcpdump --version
run_check tc -V
run_check sysctl \
    net.core.somaxconn \
    net.ipv4.tcp_max_syn_backlog \
    net.ipv4.tcp_syncookies \
    net.ipv4.tcp_fin_timeout \
    net.ipv4.ip_local_port_range \
    net.ipv4.tcp_congestion_control

printf '\n--- Loopback qdisc before test ---\n'
run_check sudo tc qdisc show dev lo
if ! tc qdisc show dev lo | grep -q 'qdisc noqueue .* root'; then
    printf 'SKIP: loopback root qdisc is not the default noqueue; no qdisc was changed.\n'
else
    printf '\n--- Temporary loopback netem check ---\n'
    if sudo tc qdisc add dev lo root netem delay 10ms; then
        qdisc_added=1
        run_check sudo tc qdisc show dev lo
        run_check ping -c 3 127.0.0.1
        cleanup
    else
        printf 'Could not add test qdisc; recording failure and leaving existing configuration untouched.\n'
    fi
fi
printf '\n--- Loopback qdisc after test ---\n'
run_check sudo tc qdisc show dev lo
printf '\nSaved output to: %s\n' "$OUT_FILE"
