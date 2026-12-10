#!/usr/bin/env bash
set -euo pipefail
cd /workspace

run_smoke_model() {
    module="$1"
    port="$2"
    db_path="$3"
    python3 -m "$module" \
        --host 127.0.0.1 --port "$port" \
        --db-path "$db_path" --no-metrics &
    server_pid=$!
    cleanup_server() {
        kill "$server_pid" 2>/dev/null || true
        wait "$server_pid" 2>/dev/null || true
    }
    trap cleanup_server EXIT INT TERM

    for attempt in $(seq 1 50); do
        if python3 -c 'import socket,sys; s=socket.create_connection(("127.0.0.1", int(sys.argv[1])), .1); s.close()' "$port" \
            >/dev/null 2>&1; then
            break
        fi
        sleep 0.1
    done
    python3 -m loadgen.smoke_client --host 127.0.0.1 --port "$port"
    cleanup_server
    trap - EXIT INT TERM
}

run_smoke() {
    run_smoke_model exam.server_threaded 9000 results/container-threaded.sqlite3
    run_smoke_model exam.server_async 9001 results/container-async.sqlite3
}

command="${1:-all}"
case "$command" in
    syntax)
        bash -n experiments/linux_sanity.sh experiments/linux_capture.sh \
            labnet/with_profile.sh labnet/container_entrypoint.sh
        echo "Linux helper shell syntax: OK"
        ;;
    sanity)
        bash experiments/linux_sanity.sh results/container-sanity.txt
        ;;
    tests)
        python3 -m unittest discover -s tests -v
        ;;
    smoke)
        run_smoke
        ;;
    crash)
        python3 -m experiments.phase3_crash_recovery
        ;;
    capture)
        shift || true
        bash experiments/linux_capture.sh results/container-capture -- "$@"
        ;;
    all)
        bash -n experiments/linux_sanity.sh experiments/linux_capture.sh \
            labnet/with_profile.sh labnet/container_entrypoint.sh
        bash experiments/linux_sanity.sh results/container-sanity.txt
        python3 -m unittest discover -s tests -v
        run_smoke
        python3 -m experiments.phase3_crash_recovery
        ;;
    *)
        echo "Usage: run_linux_container.sh syntax|sanity|tests|smoke|crash|capture|all" >&2
        exit 2
        ;;
esac
