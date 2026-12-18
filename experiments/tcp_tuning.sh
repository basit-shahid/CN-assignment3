#!/usr/bin/env bash
# E8 baseline. Isolate each setting so the analyzer cannot pool different options.
set -euo pipefail
cd "$(dirname "$0")/.."
root=$(mktemp -d -p "${TMPDIR:-/tmp}" exam-e8-XXXXXXXX)
echo "Output: $root"
for nodelay in on off; do
    for size in default 4096 65536; do
        flags=()
        if [[ $size != default ]]; then
            flags=(--send-buffer-bytes "$size" --receive-buffer-bytes "$size")
        fi
        out="$root/nodelay-$nodelay-buffer-$size"
        python3 -m experiments.load_measure --models async --clients "${CLIENTS:-50}" \
            --ramp-seconds 1 --saves 3 --repetitions 5 --seed-base 101 \
            --tcp-nodelay "$nodelay" "${flags[@]}" --output "$out"
        python3 -m experiments.analyze_load "$out/index.json" --output "$out/summary.json"
    done
done
