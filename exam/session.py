"""Exam session creation, resume, sequence handling, and server timer."""

import secrets
import time

from .store import SessionNotFound, Store


class SessionError(Exception):
    """Base class for session-level request errors."""


class ExamClosed(SessionError):
    """The exam deadline passed or the session was already submitted."""


class SessionManager:
    def __init__(self, store, duration_seconds):
        if not isinstance(store, Store):
            raise TypeError("store must be a Store")
        if duration_seconds <= 0:
            raise ValueError("duration_seconds must be positive")
        self.store = store
        self.duration_seconds = float(duration_seconds)

    def create(self, student_id, now=None):
        if not isinstance(student_id, str) or not student_id.strip():
            raise ValueError("student_id must be a non-empty string")
        now = time.time() if now is None else float(now)
        token = secrets.token_urlsafe(32)
        deadline = now + self.duration_seconds
        self.store.create_session(token, student_id.strip(), now, deadline)
        return {"token": token, "remaining": self._remaining(deadline, now)}

    @staticmethod
    def _remaining(deadline_at, now=None):
        now = time.time() if now is None else float(now)
        return max(0, int(deadline_at - now))

    def heartbeat(self, token, now=None):
        row = self._session(token)
        return {"remaining": self._remaining(row["deadline_at"], now)}

    def resume(self, token, now=None):
        row = self._session(token)
        answers = self.store.load_answers(token)
        return {
            "saved_qids": [answer["qid"] for answer in answers],
            "next_seq": row["next_seq"],
            "remaining": self._remaining(row["deadline_at"], now),
            "submitted": row["submitted_at"] is not None,
        }

    def save(self, token, seq, qid, answer, now=None):
        use_live_clock = now is None
        now = time.time() if use_live_clock else float(now)
        row = self._session(token)
        remaining = self._remaining(row["deadline_at"], now)
        if remaining <= 0 or row["submitted_at"] is not None:
            raise ExamClosed("exam is over or session is submitted")
        result = self.store.save_answer(token, seq, qid, answer, now)
        # Remaining time is recalculated from the server clock for every ACK,
        # including a retry whose original ACK may have been lost.
        ack_time = time.time() if use_live_clock else now
        result["remaining"] = self._remaining(row["deadline_at"], ack_time)
        return result

    def submit(self, token, seq, now=None):
        now = time.time() if now is None else float(now)
        row = self._session(token)
        result = self.store.submit(token, seq, now)
        result["remaining"] = self._remaining(row["deadline_at"], now)
        result["final"] = True
        return result

    def _session(self, token):
        row = self.store.get_session(token)
        if row is None:
            raise SessionNotFound("unknown session")
        return row
