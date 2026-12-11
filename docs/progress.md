# Project Progress

Updated: 2026-12-11

## Overall completion estimate

**Estimated project completion: 45% (45/100).** This is a planning estimate against the full assignment deliverables, not a grade. The shared protocol and durable core, both required server models, Linux operator preparation, and the load generator's main workload features are implemented. The estimate remains below halfway because Ubuntu validation, performance experiments, captured transport evidence, security tests, analytical results, the final report, and demo/viva preparation are still outstanding.

- **Implementation foundation:** about 90% complete (Phases 0-4 implementation and Phase 5 load-generator features are in place; cross-platform/Linux validation remains).
- **Evidence, experiments, and submission:** about 10% complete (Windows logic checks exist, but no Ubuntu performance runs or captured transport evidence have been collected).
- **Next major milestone:** validate Phase 5 on Ubuntu, including measured load-generator CPU, source-IP binding, and the 200-client smoke run; then begin the required experiments.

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

## Phase 5 — Load generator (implementation complete; Ubuntu validation pending)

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
- **Pending Ubuntu validation:** Confirm `resource` CPU capture, source-IP binding, the full launcher, and a 200-client smoke run on Ubuntu. No performance claim may use the Windows runs.
- **Scope note:** The slow-client option holds an accepted connection before LOGIN. Partial-frame slow-client measurements belong to the isolated Phase 8 security lab.

## Linux operator preparation

- Added `experiments/linux_sanity.sh` to capture environment details and safely probe loopback netem.
- Added `experiments/linux_capture.sh` for before/after socket, nstat, sockstat, sysctl, process, and optional pcap captures.
- Added `labnet/with_profile.sh` for temporary campus/broadband/mobile-like loopback profiles with cleanup.
- Added `docs/linux-runbook.md` with commands and safety/evidence instructions.
- **Pending:** Bash syntax checks and all actual Linux runs must be performed on the Ubuntu test machine. No Linux measurements have been collected here.
- Added a Docker Compose bundle (`Dockerfile`, `compose.yaml`, `run_linux_container.sh`) so the operator can use GitHub Download ZIP and one command instead of cloning and setting up Python manually. The bundle is isolated with `network_mode: none`; its first image build needs internet, and its Linux behavior still needs Ubuntu validation.

## Repository and commits

- Earlier project work is pushed to GitHub `main`; the current Phase 5 implementation and documentation updates are local and still need a commit/push.
- `AI_USAGE.md` was removed at the student's request in commit `1b20406`.
- Performance results and transport evidence have not yet been collected; Windows runs so far were logic/recovery checks only.

## Next steps

1. Commit and push the current Phase 5 implementation so the Ubuntu operator can pull it.
2. On Ubuntu, fill in `docs/environment.md`, run the 36-test suite, and perform the Phase 3 SIGKILL recovery check.
3. Run the documented 200-client smoke check against both server models; preserve the launcher CPU report and worker latency CSVs.
4. Start the required Ubuntu experiments and transport captures; do not report Windows timings as performance results.
