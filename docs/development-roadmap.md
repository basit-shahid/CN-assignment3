# Project Development Roadmap

This project is built in small phases. Finish and understand each phase before starting the next. Windows is for development and logic checks; all performance measurements and transport evidence come from Ubuntu.

| Phase | Work | Main result |
|---|---|---|
| 0. Setup | Git repository, folders, Python environment, shared config | Reproducible project skeleton; Ubuntu environment details are recorded, with privileged checks unavailable on the managed host. |
| 1. Proposal and protocol | Requirements, architecture, experiment plan, length-prefixed JSON framing | Approved design and tested frame encoder/decoder. |
| 2. Durable core | SQLite storage, idempotent saves, recovery, sessions, resume, metrics | Shared correctness logic for both servers. |
| 3. Threaded server | Thread-per-connection server, timeouts, keep-alive, crash/restart check | Required baseline server with durable ACK behavior. |
| 4. Limits and asyncio server | NAT-aware limits; asyncio server with disk writes handled by a writer thread | Second required server model, using the same shared logic. |
| 5. Load generator | Async clients, realistic exam behavior, reconnects, multiprocess load, client CPU capture | Repeatable workload generator exercised on Ubuntu for E1–E5. |
| 6. Main experiments | Capture scripts; E1, E2, E3, and E5 | Ubuntu concurrency, burst, deadline, and recovery summaries; raw evidence still needs a separate D3 archive. |
| 7. Transport experiments | E4, E6, and focused E8 runs | E4 connection-reuse/TIME_WAIT summary captured; E6 and remaining transport captures are pending. |
| 8. Security tests | Isolated-lab SYN-flood and slow-client tests | Hardening evidence and measured side effects; a bounded probe and safety runbook are prepared, but E7 is not run. |
| 9. Analysis | Confidence intervals, fairness, plots, six analytical calculations | Analysis tools are prepared; populate from Ubuntu evidence and explain model limits. |
| 10. Report and reproducibility | Final report, ethics/contribution material, `run_all.sh`, README review | Reproduction script and report outline are prepared; final report requires validated results. |
| 11. Demo and viva | Failure/recovery demo and practice questions | Demo outline and viva bank are prepared; live demonstration and practice remain. |

## How each phase proceeds

1. Learn the concepts in plain language.
2. Identify the files and small tasks for the phase.
3. Implement and review the work, keeping core logic understandable to the student.
4. Run the phase's correctness checks; use Ubuntu for performance or Linux-specific evidence.
5. Record AI assistance if applicable, answer viva questions, then commit the completed phase.

## Priority if time is short

Keep durable storage, idempotency, resume, both required server models, E1/E2/E3/E5/E7, required transport captures, and the analytical calculations. Cut optional work first: V2, selectors, uvloop, E8 extras, and optional tuning comparisons.

## Current status

- Phase 0: complete; Ubuntu 24.04.5 environment details are recorded. The managed host blocked privileged qdisc and packet-capture operations.
- Phase 1: proposal and protocol complete; commits pushed to GitHub.
- Phase 2: storage, sessions, and metrics implemented; Windows logic tests passed.
- Phase 3: threaded server, smoke client, and crash/restart script implemented; Linux SIGKILL recovery passed for both server models.
- Phase 4: shared limits, batch-save transaction, bounded asyncio writer, and asyncio server are implemented. Ubuntu validation now passes all 36 tests with clean exit; both models pass the default heartbeat/submit integration flow.
- Phase 5: load-generator implementation is in place: async students/cohorts, ramped arrivals, think time, source-IP binding, disconnect/resume with backoff, deadline spike, slow pre-login holds, per-client latency CSVs, multi-process launcher, and guarded Linux child-CPU reporting. All 36 Windows logic tests pass; E1–E5 were exercised on Ubuntu, with load-generator CPU and source-IP configuration recorded.
- Phase 6: E1, E2, E3, and E5 Ubuntu summaries are recorded with five repetitions per configuration; raw run artifacts need a separate D3 archive.
- Phase 7 development: backlog, TCP_NODELAY, keep-alive, read-timeout and socket-buffer controls; live capture sampling; E6 namespaces/manifest/fairness analysis; and an isolated heartbeat/keep-alive probe are prepared. New Phase 7 measurements and validation are still pending on a permitted Ubuntu lab.
- Phase 8 development: bounded partial-frame slow-client probe and isolated-lab run plan are prepared. E7 remains blocked until the signed ethics undertaking and isolated environment are confirmed.
- Phase 9 development: six analytical models and E6 fairness interval aggregation are prepared. Fill their inputs only with validated Ubuntu data and justified assumptions.
- Phase 10: `docs/final-report.md` and `docs/validation.md` summarize the current evidence, six analytical calculations, integration checks, and limitations. Team declarations and any required plots must be reviewed against the instructor's rubric.
- Phase 11 development: a demo outline and viva question bank are prepared. The live demo and mock viva remain.
- Ubuntu results: processed E1–E5 summaries are tracked in `results/processed/`. Detailed raw logs and run indexes are git-ignored under `results/raw/` and need a separate D3 archive. The results document limits and caveats, including the 512 in-flight cap at high concurrency and the accelerated, per-session E3 deadline.
- Linux helpers: environment sanity, before/after capture, and temporary loopback profile wrappers are prepared. The managed Ubuntu host lacks the privileges needed for qdisc and packet capture, so the remaining transport evidence needs a permitted lab host.
- A Docker Compose lab bundle is prepared for a no-clone, one-command Ubuntu workflow; its behavior on the friend's machine still needs validation.
- Next: validate the new tools on Ubuntu, archive raw evidence for D3, and arrange a permitted isolated lab for E6, packet-level transport evidence, and E7 security tests. Then fill the analytical inputs, complete the report from evidence, and rehearse the demo/viva.
