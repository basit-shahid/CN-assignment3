# Phase 3 Guide: Thread-Per-Connection Server

## What this phase adds

`exam/server_threaded.py` is V1, the required thread-per-connection TCP server. It connects Phase 1's length-prefixed JSON protocol to Phase 2's session manager, durable SQLite store, and metrics. A listener thread accepts connections; each accepted socket is handled by its own worker thread.

## Server flow

1. Run `python -m exam.server_threaded` from the repository root.
2. The server binds to `127.0.0.1:9000`, listens, and starts its metrics CSV writer.
3. `accept()` returns a new socket for each client; the server starts a handler thread for that socket.
4. The handler configures a read timeout, TCP_NODELAY, and SO_KEEPALIVE (with supported keep-alive tuning guarded by platform checks).
5. It reads bytes and gives them to `FrameDecoder`, which waits for complete framed JSON messages.
6. The dispatcher routes LOGIN, GET_PAPER, SAVE, HEARTBEAT, RESUME, and SUBMIT to the shared `SessionManager` and `Store`.
7. Responses are sent with `encode_message`. SAVE is sent as ACK only after the store's transaction returns from commit.

## Demo login

The demonstration server accepts any non-empty student ID when the password equals `exam-demo`. This is only a test credential so the protocol can be exercised. It is not production authentication; a real system needs stored password hashes and a proper credential policy.

## Run the smoke client on Windows

Start the server in one PowerShell terminal from the repository root:

```powershell
.\.venv\Scripts\python.exe -m exam.server_threaded
```

In a second terminal, run:

```powershell
.\.venv\Scripts\python.exe -m loadgen.smoke_client
```

Expected flow: LOGIN_OK, a paper with questions, SAVE ACK, heartbeat ACK, and final SUBMIT ACK. The client suppresses the session token in its printed output.

## Crash/restart check

Run from the repository root:

```powershell
.\.venv\Scripts\python.exe -m experiments.phase3_crash_recovery
```

The script chooses a local port, launches the selected server with a fresh timestamped database under `results/crash-recovery/<model>/`, logs in, saves an answer, waits for its ACK, kills the process, restarts against the same database, then resumes the token and checks the saved question ID and next sequence. Use `--model both` on Ubuntu to check both implementations.

On Windows this is a logic/recovery check using forced process termination. The output explicitly reports `linux_kill_9_evidence: False`. On Ubuntu the same script uses SIGKILL (`kill -9` behavior), and a passing Ubuntu run is the required crash-durability evidence. Preserve the output and server/database evidence required by the report; do not use Windows results as performance or Linux crash evidence.

## Current checks

- Historical Ubuntu run: 34 unit tests printed `OK`, but the process did not exit cleanly. Keep this as incomplete Ubuntu evidence.
- Threaded and asyncio crash/recovery runs both passed on Ubuntu using SIGKILL (`kill -9` behavior). The ACKed answer and next sequence were recovered. Evidence artifacts are in ignored `results/crash-recovery/<model>/<run-id>/` directories and logs under `logs/`.
- Linux Mint 22.2 run after the threaded-listener shutdown fix: all 36 tests passed and the process exited with status 0 in 8.031 seconds. This is Mint logic validation, not Ubuntu or performance evidence; see `docs/environment.md` for the log and machine details.
- Threaded and asyncio crash/recovery runs also passed on Linux Mint and explicitly reported `linux_kill_9_evidence: True`; these are local Mint results, not Ubuntu-host results.
- Earlier Windows smoke and process-restart checks are logic checks only. Keep the Ubuntu and Linux Mint crash-recovery results labeled by host; Mint recovery is not Ubuntu or performance evidence.

## Limits carried into later phases

- Shared global connection and in-flight request caps, per-IP/session limits, BUSY behavior, and absolute incomplete-frame timeouts are implemented in Phase 4.
- Slow-client security behavior still needs the isolated-lab assessment described in the proposal.
- The demo password is intentionally not real authentication.
- Windows measurements do not count. Linux performance and transport evidence is summarized in `docs/linux-results.md`; remaining transport experiments need a privileged Ubuntu host.

## Viva review

1. What work happens in the accept loop and what work happens in a client handler?
2. How does a SAVE reach durable storage before the server sends its ACK?
3. What does TCP_NODELAY change for small writes?
4. Why is the Windows forced-termination result not evidence for Ubuntu `kill -9` durability?
