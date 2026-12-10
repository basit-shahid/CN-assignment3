#!/usr/bin/env bash
# One-command entry point for the isolated Linux lab container.
set -euo pipefail

if ! command -v docker >/dev/null 2>&1; then
    echo "Docker Engine is required. Install/start Docker, then run this again." >&2
    exit 1
fi
if ! docker compose version >/dev/null 2>&1; then
    echo "Docker Compose plugin is required (check: docker compose version)." >&2
    exit 1
fi

cd "$(dirname "$0")"
mkdir -p results logs
docker compose run --build --rm linuxlab "${1:-all}"
