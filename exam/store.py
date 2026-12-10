"""SQLite-backed durable storage shared by both server models."""

import json
import sqlite3
import threading
import time
from pathlib import Path


class StoreError(Exception):
    """Base class for storage-related request errors."""


class SessionNotFound(StoreError):
    """The requested session does not exist."""


class SessionClosed(StoreError):
    """The session is submitted or its deadline has passed."""


class SequenceError(StoreError):
    """A sequence number is out of order or conflicts with a prior request."""

    def __init__(self, message, expected=None):
        super().__init__(message)
        self.expected = expected


class Store:
    """Thread-safe SQLite access; each successful write commits before return."""

    def __init__(self, db_path):
        db_path = str(db_path)
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._connection = sqlite3.connect(
            db_path, timeout=10.0, isolation_level=None, check_same_thread=False
        )
        self._connection.row_factory = sqlite3.Row
        with self._lock:
            self._connection.execute("PRAGMA foreign_keys = ON")
            self._connection.execute("PRAGMA journal_mode = WAL")
            self._connection.execute("PRAGMA synchronous = FULL")
            self._connection.execute("PRAGMA busy_timeout = 10000")
            self._create_schema()

    def _create_schema(self):
        self._connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                student_id TEXT NOT NULL,
                started_at REAL NOT NULL,
                deadline_at REAL NOT NULL,
                submitted_at REAL,
                next_seq INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS answers (
                session_token TEXT NOT NULL REFERENCES sessions(token),
                qid TEXT NOT NULL,
                seq INTEGER NOT NULL,
                answer_json TEXT NOT NULL,
                updated_at REAL NOT NULL,
                PRIMARY KEY (session_token, qid)
            );
            CREATE TABLE IF NOT EXISTS requests (
                session_token TEXT NOT NULL REFERENCES sessions(token),
                seq INTEGER NOT NULL,
                kind TEXT NOT NULL,
                qid TEXT,
                answer_json TEXT,
                PRIMARY KEY (session_token, seq)
            );
            """
        )

    def create_session(self, token, student_id, started_at, deadline_at):
        with self._lock:
            self._connection.execute(
                "INSERT INTO sessions(token, student_id, started_at, deadline_at) "
                "VALUES (?, ?, ?, ?)",
                (token, student_id, started_at, deadline_at),
            )

    def get_session(self, token):
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM sessions WHERE token = ?", (token,)
            ).fetchone()
            return dict(row) if row else None

    def save_answer(self, token, seq, qid, answer, now=None):
        """Save once; an identical retry is accepted without a second answer row."""
        result = self.save_answers_batch([{
            "token": token, "seq": seq, "qid": qid, "answer": answer, "now": now,
        }])[0]
        if isinstance(result, Exception):
            raise result
        return result

    def save_answers_batch(self, items):
        """Commit several saves in one transaction and return one result per item.

        A validation/sequence error is returned at its position without
        discarding other valid items in the same batch. Database-level errors
        abort the whole transaction and are raised to the caller.
        """
        prepared = [self._prepare_save(item) for item in items]
        if not prepared:
            return []
        with self._lock:
            connection = self._connection
            connection.execute("BEGIN IMMEDIATE")
            try:
                results = []
                for index, item in enumerate(prepared):
                    if isinstance(item, Exception):
                        results.append(item)
                        continue
                    savepoint = "save_{}".format(index)
                    connection.execute("SAVEPOINT " + savepoint)
                    try:
                        result = self._apply_prepared_save(connection, item)
                    except (StoreError, ValueError, TypeError) as exc:
                        connection.execute("ROLLBACK TO " + savepoint)
                        results.append(exc)
                    else:
                        results.append(result)
                    finally:
                        connection.execute("RELEASE " + savepoint)
                connection.commit()
                return results
            except Exception:
                if connection.in_transaction:
                    connection.rollback()
                raise

    @staticmethod
    def _prepare_save(item):
        try:
            token = item["token"]
            seq = item["seq"]
            qid = item["qid"]
            answer_json = json.dumps(
                item["answer"], separators=(",", ":"), ensure_ascii=False,
                sort_keys=True,
            )
            now = time.time() if item.get("now") is None else float(item["now"])
            if not isinstance(token, str) or not token:
                raise ValueError("token must be a non-empty string")
            if isinstance(seq, bool) or not isinstance(seq, int) or seq < 1:
                raise ValueError("seq must be a positive integer")
            if not isinstance(qid, str) or not qid:
                raise ValueError("qid must be a non-empty string")
            return {"token": token, "seq": seq, "qid": qid,
                    "answer_json": answer_json, "now": now}
        except (KeyError, TypeError, ValueError) as exc:
            return ValueError("invalid save request: {}".format(exc))

    @staticmethod
    def _apply_prepared_save(connection, item):
        token = item["token"]
        seq = item["seq"]
        qid = item["qid"]
        answer_json = item["answer_json"]
        now = item["now"]
        session = connection.execute(
            "SELECT next_seq, deadline_at, submitted_at FROM sessions "
            "WHERE token = ?", (token,)
        ).fetchone()
        if session is None:
            raise SessionNotFound("unknown session")
        if session["submitted_at"] is not None or now >= session["deadline_at"]:
            raise SessionClosed("session is submitted or past its deadline")
        prior = connection.execute(
            "SELECT kind, qid, answer_json FROM requests "
            "WHERE session_token = ? AND seq = ?", (token, seq)
        ).fetchone()
        if prior is not None:
            if (prior["kind"] == "SAVE" and prior["qid"] == qid
                    and prior["answer_json"] == answer_json):
                return {"seq": seq, "duplicate": True,
                        "next_seq": session["next_seq"]}
            raise SequenceError("sequence number was already used for different data",
                                expected=session["next_seq"])
        if seq != session["next_seq"]:
            raise SequenceError("unexpected sequence number",
                                expected=session["next_seq"])
        connection.execute(
            "INSERT INTO requests(session_token, seq, kind, qid, answer_json) "
            "VALUES (?, ?, 'SAVE', ?, ?)", (token, seq, qid, answer_json)
        )
        connection.execute(
            "INSERT INTO answers(session_token, qid, seq, answer_json, updated_at) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(session_token, qid) DO UPDATE SET "
            "seq=excluded.seq, answer_json=excluded.answer_json, "
            "updated_at=excluded.updated_at",
            (token, qid, seq, answer_json, now),
        )
        connection.execute(
            "UPDATE sessions SET next_seq = next_seq + 1 WHERE token = ?", (token,)
        )
        return {"seq": seq, "duplicate": False, "next_seq": seq + 1}

    def submit(self, token, seq, now=None):
        """Persist submission idempotently using the same per-session sequence."""
        if isinstance(seq, bool) or not isinstance(seq, int) or seq < 1:
            raise ValueError("seq must be a positive integer")
        now = time.time() if now is None else float(now)
        with self._lock:
            connection = self._connection
            connection.execute("BEGIN IMMEDIATE")
            try:
                session = connection.execute(
                    "SELECT next_seq, submitted_at FROM sessions WHERE token = ?", (token,)
                ).fetchone()
                if session is None:
                    raise SessionNotFound("unknown session")
                prior = connection.execute(
                    "SELECT kind FROM requests WHERE session_token = ? AND seq = ?",
                    (token, seq),
                ).fetchone()
                if prior is not None and prior["kind"] == "SUBMIT":
                    connection.commit()
                    return {"seq": seq, "duplicate": True,
                            "next_seq": session["next_seq"]}
                if session["submitted_at"] is not None:
                    raise SequenceError("session is already submitted",
                                        expected=session["next_seq"])
                if seq != session["next_seq"] or prior is not None:
                    raise SequenceError("unexpected sequence number",
                                        expected=session["next_seq"])
                connection.execute(
                    "INSERT INTO requests(session_token, seq, kind) VALUES (?, ?, 'SUBMIT')",
                    (token, seq),
                )
                connection.execute(
                    "UPDATE sessions SET submitted_at = ?, next_seq = next_seq + 1 "
                    "WHERE token = ?", (now, token)
                )
                connection.commit()
                return {"seq": seq, "duplicate": False, "next_seq": seq + 1}
            except Exception:
                if connection.in_transaction:
                    connection.rollback()
                raise

    def load_answers(self, token):
        with self._lock:
            if self._connection.execute(
                    "SELECT 1 FROM sessions WHERE token = ?", (token,)
            ).fetchone() is None:
                raise SessionNotFound("unknown session")
            rows = self._connection.execute(
                "SELECT qid, seq, answer_json, updated_at FROM answers "
                "WHERE session_token = ? ORDER BY qid", (token,)
            ).fetchall()
            return [
                {"qid": row["qid"], "seq": row["seq"],
                 "answer": json.loads(row["answer_json"]),
                 "updated_at": row["updated_at"]}
                for row in rows
            ]

    def close(self):
        with self._lock:
            self._connection.close()
