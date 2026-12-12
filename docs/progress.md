# Project Progress

Updated: 2026-12-12

## Overall completion estimate

**Estimated project completion: 68% (68/100).** This is a planning estimate against the full assignment deliverables, not a grade. The shared protocol and durable core, both server models, load generator, and Ubuntu E1–E5 measurements are in place. Development tooling and guides now cover the remaining security, analysis, report, reproduction, and viva work. The corresponding Ubuntu captures and validation, final data-backed calculations/report, and live demo remain; therefore the project is not submission-complete.

- **Implementation foundation:** about 95% complete (Phases 0–5 and E1–E5 harnesses are implemented; a clean final Ubuntu suite run remains).
- **Evidence, experiments, and submission:** about 52% complete (E1–E5 and crash recovery have Ubuntu measurements; required transport captures and E6/E7 remain outstanding).
- **Next major milestone:** validate the new tooling on Ubuntu, archive raw evidence, then collect the missing transport and isolated security evidence.

## Phase 0 — Repository and environment setup

- Initialized the Git repository on `main` and connected it to the GitHub remote.
- Added the project folders, `.gitignore`, `.gitattributes`, starter README, and shared configuration.
- Created a Windows Python virtual environment using Python 3.13.3.
- Added `docs/environment.md` for the Ubuntu machine results.
- **Checks:** Ubuntu 24.04.5 environment details are recorded. The managed host blocks privileged qdisc and packet-capture operations.

## Phase 1 — Proposal and protocol

- Wrote `docs/proposal.md` with stakeholders, requirements, architecture, experiment plan, calculations, risks, and limitations.
- Implemented length-prefixed JSON encoding and `FrameDecoder` in `exam/protocol.py`.
- Added protocol tests for complete frames, split frames, coalesced frames, oversized lengths, malformed JSON, and missing message types.
- Added `docs/phase1.md` to explain framing, implementation, and tests.
- **Checks:** Protocol tests passed on Windows.

## Phase 2 — Durable shared core

- Implemented SQLite WAL storage in `exam/store.py`, including save idempotency, sequence validation, submission, and recovery.
- Implemented secure session tokens, resume data, and server-authoritative time in `exam/session.py`.
- Implemented thread-safe counters, latency buckets, and periodic CSV output in `exam/metrics.py`.
- Added `tests/test_store_session.py` and `docs/phase2.md`.
- **Checks:** The full suite passed with 17 tests on Windows.
- **Checks:** The Linux SIGKILL recovery run recovered the ACKed answer and next sequence for both server models.

## Phase 3 — Thread-per-connection server

- Implemented V1 in `exam/server_threaded.py`, using the shared protocol, session manager, store, and metrics.
- Added socket timeouts, TCP_NODELAY, and guarded TCP keep-alive settings.
- Added `loadgen/smoke_client.py` for LOGIN, GET_PAPER, SAVE, HEARTBEAT, and SUBMIT.
- Added `experiments/phase3_crash_recovery.py` to ACK a save, force-stop the server, restart it with the same database, and check RESUME recovery.
- Added `docs/phase3.md`; ignored generated logs and SQLite WAL sidecars.
- **Checks:** 17 Windows unit tests passed; the smoke flow passed; Windows forced-process restart recovered the ACKed answer.
- **Checks:** Linux SIGKILL recovery passed for threaded and asyncio servers; see `docs/phase3.md`.

## Phase 4 — Limits and asyncio server

- Added `exam/limits.py` for global connection, in-flight request, pre-login per-IP, and post-login per-session caps.
- Integrated the shared limits with the threaded server; overload responses use BUSY with a retry hint.
- Added `tests/test_limits.py`, including the 40-clients-from-one-IP case.
- Added end-to-end threaded-server BUSY tests for the global and pre-login IP limits.
- Added `Store.save_answers_batch()` for one-transaction save batches with per-request validation errors.
- Added `exam/async_writer.py` with a bounded queue, short batch window, and future delivery only after batch commit.
- Added `exam/server_async.py` using asyncio streams and the shared protocol/session/store/limits/metrics.
- Added absolute incomplete-frame timeouts to both server models and expanded the Docker smoke workflow to run both.
- **Checks:** Windows logic tests passed. The Ubuntu run reported 34 tests `OK` but did not exit cleanly; rerun after merge and record the final process exit status.

## Phase 5 — Load generator

- Added `loadgen/async_client.py`, a reusable asynchronous TCP client that connects, sends the shared length-prefixed JSON frames, decodes responses with `FrameDecoder`, and closes cleanly.
- Added a 5-second connection/response timeout and `loadgen/async_smoke.py` for one complete LOGIN, GET_PAPER, SAVE, HEARTBEAT, and SUBMIT flow.
- **Windows logic check:** The async smoke flow passed against both V1 threaded and V3 asyncio servers; both returned the expected messages and final submit ACK. This was a one-client behavior check, not a performance measurement.
- Added `loadgen/student.py` to simulate one student's timed exam session, with configurable duration, autosave interval, and heartbeat interval; saves cycle through paper questions and use increasing sequence numbers.
- **Windows logic check:** A short one-second session passed against both server models, with 3 acknowledged saves, 2 heartbeats, and a final submit ACK. This is behavior validation only, not a performance measurement.
- Added `loadgen/cohort.py` to run multiple student tasks concurrently with unique IDs and a configurable concurrency semaphore.
- **Windows logic check:** A 10-student cohort completed with 10 successes and 0 failures against each server model. This is behavior validation only, not a performance measurement.
- Added a deterministic arrival ramp to `loadgen/cohort.py`; `--ramp-seconds` spreads student start times evenly over the requested window, while zero keeps immediate starts.
- **Windows logic check:** A six-student cohort ramped over 0.5 seconds completed with 6 successes and 0 failures against each server model. This is behavior validation only, not a performance measurement.
- Added an optional deterministic disconnect/reconnect in `loadgen/student.py`; after the chosen number of acknowledged saves, the client reconnects with its session token, resumes, and continues from the server's `next_seq`.
- **Windows logic check:** One student on each server model disconnected after its first save, resumed with `q1` recovered and the expected next sequence, completed 3 saves, and received the final submit ACK. This is behavior validation only, not a performance measurement.
- Added a configurable per-save disconnect probability, deterministic seeds, a reconnect cap, and exponential retry backoff with jitter for connection errors or BUSY responses. Cohort output reports resume and reconnect-attempt totals.
- **Windows logic check:** With probability 1.0 and seed 77, eight clients each resumed once and completed successfully against both server models. `tests/test_loadgen.py` also checks retry behavior after BUSY and a temporary connection error; an end-to-end server outage retry run remains pending.
- Added per-operation client timing records and CSV output in `loadgen/cohort.py`; rows include run ID, student, operation, sequence, response type, and latency in milliseconds. CSV writing happens after the cohort finishes.
- **Windows logic check:** Four-client cohorts against each server wrote valid CSVs with 36 threaded-server rows and 32 asyncio-server rows; the counts differ because scheduled heartbeat timing is affected by execution timing. This is logic validation only, not performance evidence.
- Added `loadgen/launcher.py` to split clients across multiple Python worker processes, assign unique student prefixes and global ramp positions, and give each worker a separate latency CSV.
- **Windows logic check:** Four clients split across two worker processes completed successfully against both server models; each worker returned exit code 0 and wrote its own CSV. This is behavior validation only, not a performance measurement.
- Added guarded load-generator CPU reporting with Linux `resource.RUSAGE_CHILDREN` child user+system CPU time and a clear unsupported-platform result on Windows.
- Added local source-IP binding for loopback aliases, seeded randomized think time, a shared deadline submission spike, and a configurable pre-login hold-open behavior for slow clients.
- Added `tests/test_loadgen.py`; it checks retry after BUSY responses and a temporary connection error.
- **Windows checks:** All 36 unit tests pass. A two-process cohort using two loopback source IPs, think time, slow pre-login holds, and a shared submission deadline completed against both server models. Windows reports CPU measurement as unavailable, as expected.
- **Ubuntu checks:** E1–E5 runs exercised the Linux load harness with source-IP aliases and recorded load-generator CPU. All performance values are from Ubuntu, not Windows.
- **Scope note:** The slow-client option holds an accepted connection before LOGIN. Partial-frame slow-client measurements belong to the isolated Phase 8 security lab.

## Ubuntu experiments

- E1 compared threaded and asyncio servers at 100, 500, 1,000, and 2,000 clients, with five repetitions per configuration. The configured 512 in-flight request cap limited successes at 1,000 and 2,000; report this as admission behavior, not unconstrained capacity.
- E2 ran 2,000 login-only clients over 10-second and 60-second ramps, with five repetitions per server model; all clients succeeded.
- E3 ran accelerated 15-second sessions and near-deadline saves/submits; these were per-session deadlines, not one globally synchronized two-hour exam.
- E4 compared persistent connections with reconnect/RESUME cycles and measured TIME_WAIT. `tcp_fin_timeout` remained 60 seconds, so its tuning effect is unknown.
- E5 ran 100/500 clients with 10% post-ACK disconnects and RESUME checks; all sessions completed.
- **Phase 6 status:** The main Ubuntu workload experiments E1, E2, E3, and E5 are recorded with five repetitions; the processed summaries and limitations are documented in `docs/linux-results.md`.
- **Phase 7 status:** E4 connection reuse has a processed result. Added E6 namespace setup/cleanup, expected-client manifest generation, and Jain fairness analysis. Both servers and `experiments.load_measure` now expose matching backlog, NODELAY, keep-alive, socket-buffer, read-timeout, and keep-alive-timing controls. Added an isolated heartbeat/keep-alive probe and optional live queue/counter sampling. These development changes are pending Ubuntu validation; E6 and all new transport captures remain unmeasured.
- **Phase 8 development:** Added a bounded partial-frame slow-client probe and `docs/phase8-security.md`. No E7 attack traffic has been generated; the signed ethics undertaking and isolated lab must be confirmed first.
- **Phase 9 development:** Added a six-model calculator and E6 fairness confidence-interval aggregator under `analysis/`, documented in `docs/phase9-analysis.md`. Inputs remain blank until validated Ubuntu observations and justified assumptions are available.
- **Phase 10 development:** Added a Linux reproduction entry point (`run_all.sh`), expanded the README with setup and evidence handling, and prepared a 14–15 page report outline. The final report still requires validated plots, raw evidence references, citations, and the required declarations.
- **Phase 11 development:** Added a ten-minute demo sequence and viva question bank in `docs/demo-viva.md`. The live failure/recovery demonstration and practice answers remain to be completed on Ubuntu.
- Processed summaries are tracked in `results/processed/` and detailed raw logs/run indexes are git-ignored under `results/raw/`. Archive the raw data separately for D3.
- E6 heterogenous network profiles, E7 isolated security tests, packet-level transport captures, analytical calculations, and report/demo materials remain.

## Linux operator preparation

- Added `experiments/linux_sanity.sh` to capture environment details and safely probe loopback netem.
- Added `experiments/linux_capture.sh` for before/after socket, nstat, sockstat, sysctl, process, and optional pcap captures.
- Added `labnet/with_profile.sh` for temporary campus/broadband/mobile-like loopback profiles with cleanup.
- Added `docs/linux-runbook.md` with commands and safety/evidence instructions.
- **Checks:** Ubuntu sanity and Bash syntax checks were recorded by the operator. Privileged qdisc and pcap steps remain unavailable on that managed host.
- Added a Docker Compose bundle (`Dockerfile`, `compose.yaml`, `run_linux_container.sh`) so the operator can use GitHub Download ZIP and one command instead of cloning and setting up Python manually. The bundle is isolated with `network_mode: none`; its first image build needs internet, and its Linux behavior still needs Ubuntu validation.
- **Linux Mint development validation (2026-12-12):** On `basit-HP-EliteBook-8440p` (Mint 22.2, kernel 6.14.0-29-generic, Python 3.12.3, i5 M 520, 2 cores/4 threads, 3.6 GiB RAM), investigation found `test_server_limits` left its non-daemon server thread blocked in `accept()` during teardown. Adding a 0.25-second listener accept timeout and asserting teardown termination fixed the shutdown hang. The focused server/writer set passed 9 tests; the full suite then passed all 36 tests and exited 0 in 8.031 seconds. Both crash-recovery models confirmed Linux SIGKILL evidence. A 10-client, one-repetition pilot completed 10/10 clients per model; load-generator CPU was 0.116962 s threaded and 0.111906 s async. The pilot is not reportable performance evidence. Archive details/checksum and raw output paths are in `docs/environment.md`. Mint loopback results are not Ubuntu-host or production evidence. The qdisc read was denied and no qdisc/sysctl changes were made.

## Repository and commits

- Linux measurement harness and processed E1–E5 results have been reviewed and merged into `main`.
- `AI_USAGE.md` was removed at the student's request in commit `1b20406`.
- Raw E1–E5 logs and sanity captures are git-ignored and must be retained in the separate D3 evidence archive.

## Next steps

1. Archive the raw logs, JSONL request records, server logs, and sanity capture separately for D3.
2. Run the corrected 36-test suite on the documented Ubuntu host and confirm clean process exit there; the clean Mint result does not replace Ubuntu validation.
3. When Ubuntu access is available, validate Phase 7 tools and collect its required transport captures using `docs/phase7.md`.
4. Complete Phase 8 only after the ethics undertaking and isolated-lab conditions are met; use `docs/phase8-security.md`.
5. Complete Ubuntu validation of `run_all.sh` and new analysis/probe tools; fill analysis inputs only from captured data.
6. Write the final report using the outline, include required declarations and evidence links, then perform the live demo and viva practice.
