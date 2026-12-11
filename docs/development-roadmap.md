# Project Development Roadmap

This project is built in small phases. Finish and understand each phase before starting the next. Windows is for development and logic checks; all performance measurements and transport evidence come from Ubuntu.

| Phase | Work | Main result |
|---|---|---|
| 0. Setup | Git repository, folders, Python environment, shared config | Reproducible project skeleton. Ubuntu machine check is deferred until available. |
| 1. Proposal and protocol | Requirements, architecture, experiment plan, length-prefixed JSON framing | Approved design and tested frame encoder/decoder. |
| 2. Durable core | SQLite storage, idempotent saves, recovery, sessions, resume, metrics | Shared correctness logic for both servers. |
| 3. Threaded server | Thread-per-connection server, timeouts, keep-alive, crash/restart check | Required baseline server with durable ACK behavior. |
| 4. Limits and asyncio server | NAT-aware limits; asyncio server with disk writes handled by a writer thread | Second required server model, using the same shared logic. |
| 5. Load generator | Async clients, realistic exam behavior, reconnects, multiprocess load, client CPU capture | Repeatable workload generator. First Ubuntu smoke test. |
| 6. Main experiments | Capture scripts; E1, E2, E3, and E5 | Concurrency, burst, deadline, and recovery evidence. |
| 7. Transport experiments | E4, E6, and focused E8 runs | Captured transport behavior and heterogeneous-client results. |
| 8. Security tests | Isolated-lab SYN-flood and slow-client tests | Hardening evidence and measured side effects. |
| 9. Analysis | Confidence intervals, fairness, plots, six analytical calculations | Measurements explained and compared with models. |
| 10. Report and reproducibility | Final report, ethics/contribution material, `run_all.sh`, README review | Reproducible submission with limitations stated. |
| 11. Demo and viva | Failure/recovery demo and practice questions | Clear presentation and ability to explain design decisions. |

## How each phase proceeds

1. Learn the concepts in plain language.
2. Identify the files and small tasks for the phase.
3. Implement and review the work, keeping core logic understandable to the student.
4. Run the phase's correctness checks; use Ubuntu for performance or Linux-specific evidence.
5. Record AI assistance if applicable, answer viva questions, then commit the completed phase.

## Priority if time is short

Keep durable storage, idempotency, resume, both required server models, E1/E2/E3/E5/E7, required transport captures, and the analytical calculations. Cut optional work first: V2, selectors, uvloop, E8 extras, and optional tuning comparisons.

## Current status

- Phases 0–5 are implemented. Local loopback works on the Ubuntu 24.04.5 host, and E1–E5 repeated measurements plus threaded/async Linux SIGKILL recovery are complete.
- The measured evidence is summarized in `docs/linux-results.md`; raw results are retained (git-ignored) in `results/raw/`.
- Unit tests reported 34 passing but the runner needed interruption after its summary; compile and shell syntax checks passed.
- E6 and packet-level transport evidence need a host with `CAP_NET_ADMIN`/capture privileges. E7 still requires the isolated lab and ethics conditions.
- Analysis/reporting, proposal calculations, final reproducibility review, and viva/demo preparation remain.
