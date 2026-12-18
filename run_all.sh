#!/usr/bin/env bash
# Reproduce correctness checks and E1-E5/E4/crash runs on the Ubuntu host.
set -euo pipefail

usage() {
    cat <<'EOF'
Usage: bash run_all.sh full

Runs the correctness suite, Linux crash-recovery check, E1-E5 workloads, and
E4 connection-reuse experiment. This is a full experiment run, not a quick
smoke test. E6 needs the isolated namespace setup; E7 needs ethics approval
and an isolated security lab, so neither is run automatically.
EOF
}

MODE="${1:-}"
if [[ "$MODE" == "-h" || "$MODE" == "--help" ]]; then
    usage
    exit 0
fi
if [[ "$MODE" != "full" ]]; then
    usage
    exit 2
fi
if [[ "$(uname -s)" != "Linux" ]]; then
    echo "Run this reproduction script on Ubuntu/Linux, not Windows." >&2
    exit 1
fi

OPEN_FILES="$(ulimit -n)"
if [[ "$OPEN_FILES" != "unlimited" && "$OPEN_FILES" -lt 4096 ]]; then
    echo "Raise the open-file limit before running the full suite (current: $OPEN_FILES)." >&2
    echo "In this shell, try: ulimit -n 4096" >&2
    exit 1
fi

RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)"
RAW_ROOT="results/raw/reproduction-$RUN_ID"
mkdir -p "$RAW_ROOT"
{
    echo "run_id=$RUN_ID"
    if [[ -e .git ]] && git rev-parse --verify HEAD >/dev/null 2>&1; then
        echo "commit=$(git rev-parse --short HEAD)"
        echo "branch=$(git branch --show-current)"
        echo "working_tree:"
        git status --short --branch
    else
        echo "Source archive without Git metadata"
    fi
    echo "python=$(python3 --version 2>&1)"
    echo "kernel=$(uname -a)"
    echo "ulimit_n=$(ulimit -n)"
    echo "nproc=$(nproc)"
    echo "ss summary:"
    ss -s
    echo "sysctls:"
    sysctl net.core.somaxconn net.ipv4.tcp_max_syn_backlog \
        net.ipv4.tcp_syncookies net.ipv4.tcp_fin_timeout \
        net.ipv4.ip_local_port_range net.ipv4.tcp_congestion_control
} > "$RAW_ROOT/environment.txt" 2>&1

run_capture() {
    name="$1"
    shift
    CAPTURE_SAMPLE_INTERVAL="${CAPTURE_SAMPLE_INTERVAL:-0.25}" \
        bash experiments/linux_capture.sh "$RAW_ROOT/$name/capture" -- "$@"
}

analyze_load_run() {
    experiment="$1"
    python3 -m experiments.analyze_load \
        "$RAW_ROOT/$experiment/load/index.json" \
        --output "$RAW_ROOT/$experiment/analysis.json"
}

echo "Raw evidence directory: $RAW_ROOT"
echo "Running correctness suite..."
run_capture correctness python3 -m unittest discover -s tests -v

echo "Running crash recovery for both server models..."
run_capture crash-recovery \
    python3 -m experiments.phase3_crash_recovery --model both

echo "Running E1 concurrency..."
run_capture E1-concurrency \
    python3 -m experiments.load_measure --models threaded async \
      --clients 100 500 1000 2000 --ramp-seconds 1 --saves 3 --save-interval 1 \
      --source-ip-count 64 --max-inflight 2000 --repetitions 5 \
      --output "$RAW_ROOT/E1-concurrency/load"
analyze_load_run E1-concurrency

echo "Running E2 login bursts..."
run_capture E2-burst-10s \
    python3 -m experiments.load_measure --models threaded async \
      --clients 2000 --ramp-seconds 10 --workload login-only \
      --source-ip-count 64 --max-inflight 2000 --repetitions 5 \
      --output "$RAW_ROOT/E2-burst-10s/load"
analyze_load_run E2-burst-10s
run_capture E2-burst-60s \
    python3 -m experiments.load_measure --models threaded async \
      --clients 2000 --ramp-seconds 60 --workload login-only \
      --source-ip-count 64 --max-inflight 2000 --repetitions 5 \
      --output "$RAW_ROOT/E2-burst-60s/load"
analyze_load_run E2-burst-60s

echo "Running E3 deadline workload..."
run_capture E3-deadline \
    python3 -m experiments.load_measure --models threaded async \
      --clients 50 100 --ramp-seconds 10 --exam-duration-seconds 15 \
      --submit-before-deadline 3 --heartbeat-interval 5 \
      --source-ip-count 16 --repetitions 5 \
      --output "$RAW_ROOT/E3-deadline/load"
analyze_load_run E3-deadline

echo "Running E4 connection reuse..."
run_capture E4-connection-reuse \
    python3 -m experiments.connection_reuse --repetitions 5 \
      --output "$RAW_ROOT/E4-connection-reuse/load"

echo "Running E5 disconnect/resume..."
run_capture E5-reconnect \
    python3 -m experiments.load_measure --models threaded async \
      --clients 100 500 --ramp-seconds 10 --save-interval 0.2 \
      --disconnect-rate 0.1 --source-ip-count 16 --max-inflight 600 \
      --repetitions 5 --output "$RAW_ROOT/E5-reconnect/load"
analyze_load_run E5-reconnect

echo "Reproduction run finished. Preserve $RAW_ROOT as the raw D3 archive."
echo "E6/E7 and remaining transport captures require the approved lab procedures."
