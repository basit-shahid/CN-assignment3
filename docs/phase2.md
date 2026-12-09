# Phase 2 Guide: Durable Storage, Sessions, and Metrics

This phase adds shared logic that both the threaded and asyncio servers will call. It does not implement either network server.

## The important guarantee

For an answer save, the server must complete the SQLite transaction before it sends the ACK. If the connection drops after the database commit but before the ACK reaches the client, the client may retry. The retry must be recognized without making a second logical save.

SQLite is opened in WAL mode with `synchronous=FULL`. WAL records changes separately from the main database file. The FULL setting asks SQLite to sync the WAL at transaction commit. The actual crash guarantee still depends on the filesystem and storage device; the required kill/restart durability proof must be run on Ubuntu.

## `exam/store.py`

### Tables

- `sessions` stores the token, student ID, start time, deadline, submission time, and next expected sequence.
- `answers` stores the latest answer per question. Its primary key is `(session_token, qid)`, so updating an answer replaces that question's current row.
- `requests` remembers each consumed sequence and its request content. Its primary key `(session_token, seq)` lets the server detect a retry and reject reuse of a sequence for different data.

### Main methods

- `create_session(...)` inserts the durable session row.
- `get_session(token)` returns session state or `None`.
- `save_answer(token, seq, qid, answer, now)` begins an immediate transaction, checks sequence/idempotency, records the request, updates the answer and next sequence, and commits. Only after commit does it return.
- `submit(token, seq, now)` records submission using the same sequence and retry rules.
- `load_answers(token)` returns current saved answers. A missing token raises `SessionNotFound`.
- `close()` closes the SQLite connection.

One `Store` instance protects its shared connection with a lock. `BEGIN IMMEDIATE` reserves the write transaction before checking sequence state, preventing two handler threads from accepting the same next sequence at once. The threaded server can share this safely, though serialized writes may limit throughput. The asyncio writer-thread design will also use this store without blocking the event loop.

`SequenceError.expected` tells the caller what sequence the server currently expects. An exact retry returns `duplicate=True` and does not create another answer. Reusing a sequence for another question or answer is rejected.

## `exam/session.py`

`SessionManager` coordinates storage with exam rules:

- `create(student_id, now)` generates an unguessable token with `secrets.token_urlsafe`, stores start and deadline times, and returns token plus remaining time.
- `heartbeat(token, now)` computes remaining time from the stored deadline.
- `resume(token, now)` returns saved question IDs, the next sequence, remaining time, and whether the session was submitted.
- `save(...)` rejects saves after the deadline or after submission, delegates the transaction to the store, and includes server-calculated remaining time in the ACK data.
- `submit(...)` persists an idempotent submission and returns final ACK data.

The optional `now` arguments make time behavior deterministic in tests. Production callers omit them so the server clock is used.

## `exam/metrics.py`

`Metrics` holds named counters and cumulative latency buckets. A lock protects the shared counters because request handlers may update them from multiple threads. `start_csv_writer(path)` starts a daemon thread that appends a timestamped snapshot periodically (one second by default); `stop_csv_writer()` signals it and waits for it to finish. Metric CSV writing is outside the asyncio event loop when used with the asyncio server.

Latency buckets are cumulative upper bounds in seconds (for example, the `0.005` bucket counts observations at or below 5 ms). `latency_all` counts all recorded observations.

## Tests and what they prove

`tests/test_store_session.py` covers:

- A repeated identical SAVE returns a duplicate result and leaves one current answer.
- Reusing a sequence with different data is rejected.
- Out-of-order sequence numbers report the expected sequence.
- A newer save updates the current answer for the same question.
- Closing and reopening SQLite recovers the session and answer.
- Heartbeats and resume use the server deadline.
- Saves after the deadline are rejected.
- SUBMIT retries are idempotent.
- Metrics counters and latency buckets update correctly.

Run the logic tests on Windows with:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The current test result was 17 passing tests. These are logic checks, not performance or crash-durability evidence. Later, run the kill-and-restart durability test on Ubuntu and confirm zero lost acknowledged answers.

## Viva review

1. Why does the ACK come after the transaction commit?
2. How does the `requests` table distinguish an exact retry from a changed request using the same sequence?
3. Why is `next_seq` stored in the session row?
4. Why does the asyncio version need a writer thread even though this storage class uses a lock?
5. What does `synchronous=FULL` ask SQLite to do, and why must durability still be tested on Ubuntu?

## Next phase

Phase 3 will put a TCP thread-per-connection server around this shared protocol, session manager, and store. It will configure timeouts, TCP_NODELAY, guarded keep-alive options, and exercise crash/restart recovery.
