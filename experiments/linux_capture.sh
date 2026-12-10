#!/usr/bin/env bash
# Capture before/after Linux transport and host snapshots around one command.
set -u

if [[ $# -lt 1 ]]; then
    echo "Usage: $0 OUTPUT_DIR [-- COMMAND [ARG...]]" >&2
    exit 2
fi

OUT_DIR="$1"
shift
if [[ "${1:-}" == "--" ]]; then shift; fi
mkdir -p "$OUT_DIR"
IFACE="${CAPTURE_IFACE:-lo}"
PCAP_PID=""

snapshot() {
    label="$1"
    {
        echo "Captured: $(date -Is)"
        echo "Kernel: $(uname -r)"
        echo "Python: $(python3 --version 2>&1)"
        echo "Host CPU count: $(nproc)"
        echo "Load and memory:"
        uptime
        free -h
        echo "Socket summary:"
        ss -s
        echo "Listening TCP sockets:"
        ss -lntp
        echo "TCP socket details:"
        ss -ti
        echo "sockstat:"
        cat /proc/net/sockstat
        echo "TCP sysctls:"
        sysctl net.core.somaxconn net.ipv4.tcp_max_syn_backlog \
            net.ipv4.tcp_syncookies net.ipv4.tcp_fin_timeout \
            net.ipv4.ip_local_port_range net.ipv4.tcp_congestion_control
        echo "Top CPU/memory processes:"
        ps -eo pid,ppid,%cpu,%mem,etimes,cmd --sort=-%cpu | head -n 30
    } > "$OUT_DIR/$label.txt" 2>&1
    nstat -az > "$OUT_DIR/nstat-$label.txt" 2>&1 || true
}

stop_capture() {
    if [[ -n "$PCAP_PID" ]]; then
        sudo kill -INT "$PCAP_PID" 2>/dev/null || true
        wait "$PCAP_PID" 2>/dev/null || true
        PCAP_PID=""
    fi
}
trap stop_capture EXIT INT TERM

snapshot before
if command -v tcpdump >/dev/null 2>&1; then
    if sudo -v; then
        sudo tcpdump -i "$IFACE" -s 128 -U -w "$OUT_DIR/traffic.pcap" \
            > "$OUT_DIR/tcpdump.log" 2>&1 &
        PCAP_PID=$!
        sleep 1
    else
        echo "tcpdump skipped: sudo authorization unavailable" > "$OUT_DIR/tcpdump.log"
    fi
else
    echo "tcpdump skipped: command not installed" > "$OUT_DIR/tcpdump.log"
fi

command_status=0
if [[ $# -gt 0 ]]; then
    printf 'Running command:' > "$OUT_DIR/workload.txt"
    printf ' %q' "$@" >> "$OUT_DIR/workload.txt"
    printf '\nStarted: %s\n' "$(date -Is)" >> "$OUT_DIR/workload.txt"
    "$@" >> "$OUT_DIR/workload.txt" 2>&1 || command_status=$?
else
    echo "No workload command supplied; captured snapshots only." > "$OUT_DIR/workload.txt"
fi

stop_capture
snapshot after
diff -u "$OUT_DIR/nstat-before.txt" "$OUT_DIR/nstat-after.txt" \
    > "$OUT_DIR/nstat-diff.txt" || true
echo "Finished: $(date -Is)" >> "$OUT_DIR/workload.txt"
exit "$command_status"
