# Assignment 3: Online Exam Server

A TCP exam server project comparing thread-per-connection and asyncio concurrency models, with load testing and transport-layer analysis.

## Development and measurements

Develop and run logic checks on Windows if convenient. All performance measurements and transport evidence reported for the assignment must be collected on the Ubuntu test machine. See `docs/environment.md` for its recorded environment.

## Final report and validation

See [the final report](docs/final-report.md) for measured findings, analysis, calculations, and remaining evidence limits. [The validation record](docs/validation.md) lists checks and rerun commands.

## Project layout

- `exam/` — shared protocol, storage, session, limits, metrics, and server implementations
- `loadgen/` — asynchronous load clients and launcher
- `labnet/` — isolated network emulation setup
- `experiments/` — experiment and capture scripts
- `tests/` — correctness tests
- `results/` — processed, committed experiment results
- `docs/` — environment notes, design, and report materials

## Setup

The server and load generator use only Python's standard library. From the
repository root, create a virtual environment and install no third-party
packages:

```bash
python3 -m venv .venv
source .venv/bin/activate
python --version
```

If virtual-environment creation reports that `ensurepip` is unavailable, the
project has no third-party dependencies, so this also works:

```bash
python3 -m venv --without-pip .venv
```

On Windows, use `.venv\Scripts\python.exe` for logic checks. Windows results
are not performance or transport evidence.

## Reproduction

On the Ubuntu measurement machine, first follow `docs/linux-runbook.md` and
record the environment and available privileges. The complete E1-E5/E4 and
crash-recovery run is deliberately explicit because it takes time and produces
raw logs:

```bash
bash run_all.sh full
```

The script requires an open-file limit of at least 4096 and writes a
timestamped raw run under git-ignored `results/raw/`. Archive that directory
separately for D3. It runs the unit suite and captures Linux state, but does
not automatically run E6 or E7: E6 needs the isolated namespace setup, while
E7 requires the signed ethics undertaking and isolated security lab. See
`docs/phase7.md` and `docs/phase8-security.md` before those steps.

Processed, reviewed summaries belong in `results/processed/` and are committed.
See `docs/linux-results.md`, `docs/progress.md`, and `docs/report-outline.md`
for the current evidence status and report structure. Do not describe planned
or unvalidated experiments as completed.
