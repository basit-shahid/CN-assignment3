# Project Progress

Updated: 2026-12-11

## Overall completion estimate

**Estimated project completion: 40% (40/100).** This is a planning estimate against the full assignment deliverables, not a grade. The shared protocol and durable core, both required server models, Linux operator preparation, and the load generator's client/session/cohort/ramp/reconnect foundations are in place. The estimate remains below halfway because important load-generator features, Ubuntu validation, performance experiments, captured transport evidence, security tests, analytical results, the final report, and demo/viva preparation are still outstanding.

- **Implementation foundation:** about 80% complete (Phases 0-4 implementation and most basic Phase 5 workload behavior are in place; latency logs, multi-process launching, and load-generator CPU capture remain).
- **Evidence, experiments, and submission:** about 10% complete (Windows logic checks exist, but no Ubuntu performance runs or captured transport evidence have been collected).
- **Next major milestone:** finish the load-generator instrumentation, validate the project on Ubuntu, then begin the required measured experiments.

## Phase 0 — Repository and environment setup

- Initialized the Git repository on `main` and connected it to the GitHub remote.
- Added the project folders, `.gitignore`, `.gitattributes`, starter README, and shared configuration.
- Created a Windows Python virtual environment using Python 3.13.3.
- Added `docs/environment.md` for the Ubuntu machine results.
- **Pending:** Ubuntu sanity-check commands and machine details; the test machine was not available yet.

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
- **Pending:** Verify acknowledged-save durability with the required Ubuntu crash test.

## Phase 3 — Thread-per-connection server

- Implemented V1 in `exam/server_threaded.py`, using the shared protocol, session manager, store, and metrics.
- Added socket timeouts, TCP_NODELAY, and guarded TCP keep-alive settings.
- Added `loadgen/smoke_client.py` for LOGIN, GET_PAPER, SAVE, HEARTBEAT, and SUBMIT.
- Added `experiments/phase3_crash_recovery.py` to ACK a save, force-stop the server, restart it with the same database, and check RESUME recovery.
- Added `docs/phase3.md`; ignored generated logs and SQLite WAL sidecars.
- **Checks:** 17 Windows unit tests passed; the smoke flow passed; Windows forced-process restart recovered the ACKed answer.
- **Pending:** Run the crash/restart script on Ubuntu. Only its Linux SIGKILL run provides the required `kill -9` evidence.

## Phase 4 — Limits and asyncio server (in progress)

- Added `exam/limits.py` for global connection, in-flight request, pre-login per-IP, and post-login per-session caps.
- Integrated the shared limits with the threaded server; overload responses use BUSY with a retry hint.
- Added `tests/test_limits.py`, including the 40-clients-from-one-IP case.
- Added end-to-end threaded-server BUSY tests for the global and pre-login IP limits.
- Added `Store.save_answers_batch()` for one-transaction save batches with per-request validation errors.
- Added `exam/async_writer.py` with a bounded queue, short batch window, and future delivery only after batch commit.
- Added `exam/server_async.py` using asyncio streams and the shared protocol/session/store/limits/metrics.
- Added absolute incomplete-frame timeouts to both server models and expanded the Docker smoke workflow to run both.
- **Checks:** 34 unit tests passed on Windows, including asyncio end-to-end, slow partial-frame behavior, and writer shutdown draining. Ubuntu checks and performance evidence remain pending.

## Phase 5 — Load generator (started)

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
- **Windows logic check:** With probability 1.0 and seed 77, eight clients each resumed once and completed successfully against both server models. The successful reconnect path was exercised; retrying a temporarily unavailable server/BUSY response still needs a targeted check.
- Added per-operation client timing records and CSV output in `loadgen/cohort.py`; rows include run ID, student, operation, sequence, response type, and latency in milliseconds. CSV writing happens after the cohort finishes.
- **Windows logic check:** Four-client cohorts against each server wrote valid CSVs with 36 threaded-server rows and 32 asyncio-server rows; the counts differ because scheduled heartbeat timing is affected by execution timing. This is logic validation only, not performance evidence.
- **Remaining:** Multi-process launching and load-generator CPU capture. Retry-on-BUSY/outage still needs a targeted check.

## Linux operator preparation

- Added `experiments/linux_sanity.sh` to capture environment details and safely probe loopback netem.
- Added `experiments/linux_capture.sh` for before/after socket, nstat, sockstat, sysctl, process, and optional pcap captures.
- Added `labnet/with_profile.sh` for temporary campus/broadband/mobile-like loopback profiles with cleanup.
- Added `docs/linux-runbook.md` with commands and safety/evidence instructions.
- **Pending:** Bash syntax checks and all actual Linux runs must be performed on the Ubuntu test machine. No Linux measurements have been collected here.
- Added a Docker Compose bundle (`Dockerfile`, `compose.yaml`, `run_linux_container.sh`) so the operator can use GitHub Download ZIP and one command instead of cloning and setting up Python manually. The bundle is isolated with `network_mode: none`; its first image build needs internet, and its Linux behavior still needs Ubuntu validation.

## Repository and commits

- The work through commit `1b20406` is pushed to GitHub `main`.
- `AI_USAGE.md` was removed at the student's request in commit `1b20406`.
- Performance results and transport evidence have not yet been collected; Windows runs so far were logic/recovery checks only.

## Next steps

1. When Ubuntu is available, fill in `docs/environment.md` with the requested system details.
2. Run the Phase 3 crash/recovery script on Ubuntu and preserve its output as evidence.
3. Continue Phase 4: implement SQLite batch commits through a dedicated writer thread, then build the asyncio server.
4. Continue the required Ubuntu experiments and transport captures before reporting performance conclusions.
