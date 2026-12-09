# Assignment 3: Online Exam Server

A TCP exam server project comparing thread-per-connection and asyncio concurrency models, with load testing and transport-layer analysis.

## Development and measurements

Develop and run logic checks on Windows if convenient. All performance measurements and transport evidence reported for the assignment must be collected on the Ubuntu test machine. See `docs/environment.md` for its recorded environment.

## Project layout

- `exam/` — shared protocol, storage, session, limits, metrics, and server implementations
- `loadgen/` — asynchronous load clients and launcher
- `labnet/` — isolated network emulation setup
- `experiments/` — experiment and capture scripts
- `tests/` — correctness tests
- `results/` — processed, committed experiment results
- `docs/` — environment notes, design, and report materials

## Setup

Create a virtual environment with `python -m venv .venv`. The initial server and load generator use only Python's standard library.
