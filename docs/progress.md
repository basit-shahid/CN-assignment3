# Project Progress

Updated: 2026-12-11

## Status summary

The core software and Linux experiments E1–E5 are implemented and have run on Ubuntu, including threaded and asyncio server comparisons and Linux SIGKILL recovery. The repo is **not yet complete against the proposal**: E6 network-profile/fairness testing, E7 isolated security evidence, several packet-level transport measurements, six analytical calculations, and the final report/reproducibility/demo materials remain. See [Linux results](linux-results.md) for measurements and caveats.

## Phase completion

- **Phases 0–4 — implementation:** proposal/protocol, durable SQLite/session core, threaded server, admission limits, and asyncio server are implemented.
- **Phase 5 — load tools:** asynchronous clients, exam workload, repeated experiment harness, and Student-t confidence-interval analyzer are implemented.
- **Linux validation:** Ubuntu 24.04.5 / Python 3.12.3 / kernel 7.0.0-44; E1–E5 and dual-model Linux SIGKILL recovery completed. Results are summarized under `results/processed/`; raw detail is preserved under git-ignored `results/raw/`.
- **Test status:** 34 unit tests printed `OK`, but the test process hung after the final summary and was interrupted. Compile and shell syntax checks passed. Rerun the suite in a normal Ubuntu shell and confirm clean process exit.
- **Transport and security:** E4 connection reuse was measured, but changing `tcp_fin_timeout` was not. E6 and packet capture require privileges unavailable in this managed environment. E7 requires an isolated lab and ethics conditions; it was not run.
- **Analysis/submission:** E1–E5 descriptive/statistical summaries are checked in. Full proposal calculations, fairness analysis for heterogeneous clients, final report, `run_all.sh`/reproducibility review, and viva/demo preparation are outstanding.

## Experiment record

| Experiment | Status | Evidence |
|---|---|---|
| E1 concurrency | 5 repetitions per model at 100, 500, 1,000, 2,000 | `results/processed/E1-concurrency.json`; 512 in-flight server request limit constrains 1,000+ client success. |
| E2 login bursts | 2,000 clients over 10 s and 60 s, 5 repetitions/model | `results/processed/E2-burst-10s.json`, `E2-burst-60s.json`; all clients succeeded. |
| E3 deadline | 50 and 100 clients, 5 repetitions/model, accelerated 15 s session | `results/processed/E3-deadline.json`; all sessions succeeded.
| E4 connection reuse | 200 requests/repetition, 5 repetitions/model | `results/processed/E4-connection-reuse.json`; persistent vs reconnect cycle latency and TIME_WAIT deltas. `tcp_fin_timeout` stayed at 60 s.
| E5 reconnect/resume | 100 and 500 clients, 5 repetitions/model, 10% post-ACK disconnect | `results/processed/E5-reconnect.json`; all sessions succeeded and acknowledged state resumed.
| Phase 3 crash recovery | Threaded and asyncio, Linux SIGKILL | Per-run evidence under ignored `results/crash-recovery/`; both recovered acknowledged answer and next sequence.
| E6 network profiles/fairness | Pending | Needs qdisc/CAP_NET_ADMIN host and heterogeneous per-client paths.
| E7 security | Pending | Needs isolated lab and ethics conditions.

## Repository

Earlier work through commit `1b20406` is pushed to GitHub `main`. The current changes and new results in this working tree have **not** been committed or pushed.
