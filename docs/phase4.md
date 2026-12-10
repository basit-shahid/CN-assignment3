# Phase 4 Guide: Admission Limits and Async Server

Phase 4 is in progress. Its goal is to add bounded admission and V3 asyncio while keeping the threaded and async servers behaviorally comparable.

## Step 1 completed: shared limit manager

`exam/limits.py` tracks four quantities:

- Global accepted connections.
- Pre-login connections per source IP (loose, default 64, so a 40-student NAT test fits).
- Authenticated connections per session (strict, default 2).
- Requests currently being handled (global in-flight cap).

`Limits.acquire(ip)` returns a `ConnectionLease` or a rejection reason. A lease moves from its pre-login IP bucket to a session bucket after LOGIN or RESUME. Closing the lease releases its slots. `try_begin_request()` / `end_request()` bound work already in progress. Rejections are intended to produce `BUSY` with `retry_after`.

The defaults are initial values, not measured Ubuntu capacity. Tune them from host limits and experiment results.

The threaded server now uses `Limits`, so V1 and V3 can use one shared policy. It returns BUSY when global or pre-login admission is full and when a resumed session already has its allowed concurrent connections. TCP-level tests check BUSY responses for the global and pre-login IP caps.

## Step 2 completed: batch storage transaction

`Store.save_answers_batch(items)` validates a group of save requests and applies the valid requests under one SQLite transaction. It uses a savepoint for each request, so a bad sequence in one item can return that item's error without discarding other valid saves. The method commits once after processing the batch. `save_answer(...)` now delegates to a one-item batch, preserving the existing threaded-server behavior.

This is the storage primitive the asyncio writer thread will use. It must resolve request futures only after this method returns successfully, because return happens after the shared commit.

The Windows unit suite currently passes 27 tests, including limit admission, TCP BUSY responses, sequential multi-save batches, and per-item batch errors. These are logic checks; no Ubuntu measurement has been made.

## Next Phase 4 steps

1. Build a bounded queue and dedicated writer thread for asyncio. Collect requests for a short group-commit window, commit the batch, and only then resolve each request's future so its handler can send ACK.
2. Implement `exam/server_async.py` using asyncio streams and the same protocol, `SessionManager`, `Store`, `Limits`, and metrics.
3. Run identical protocol smoke behavior against threaded and asyncio versions.

Do not run SQLite writes or commits directly in the asyncio event loop. The writer thread must signal completion back to the event loop safely.

## Windows logic checks versus Ubuntu testing

Use Windows for unit and small behavior checks. Use Ubuntu for concurrency measurements, transport evidence, and Linux crash proof. The phase 3 crash script was tested with Windows process termination; only its Ubuntu SIGKILL run counts as `kill -9` evidence.
