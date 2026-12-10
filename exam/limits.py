"""Thread-safe admission limits shared by the threaded and asyncio servers."""

import threading

from .config import (
    BUSY_RETRY_AFTER_SECONDS,
    MAX_CONNECTIONS,
    MAX_INFLIGHT_REQUESTS,
    PER_SESSION_CONNECTION_LIMIT,
    PRELOGIN_PER_IP_LIMIT,
)


class ConnectionLease:
    """Tracks the limit slots held by one accepted connection."""

    def __init__(self, manager, client_ip):
        self._manager = manager
        self.client_ip = client_ip
        self.session_token = None
        self._closed = False

    def bind_session(self, session_token):
        """Move this connection from the pre-login IP bucket to a session."""
        return self._manager._bind_session(self, session_token)

    def close(self):
        """Release this connection's slots; safe to call more than once."""
        self._manager._release(self)


class Limits:
    """Enforce global, pre-login per-IP, per-session, and in-flight caps."""

    def __init__(
        self,
        max_connections=MAX_CONNECTIONS,
        max_inflight=MAX_INFLIGHT_REQUESTS,
        prelogin_per_ip=PRELOGIN_PER_IP_LIMIT,
        per_session=PER_SESSION_CONNECTION_LIMIT,
        retry_after=BUSY_RETRY_AFTER_SECONDS,
    ):
        values = (max_connections, max_inflight, prelogin_per_ip, per_session)
        if any(isinstance(value, bool) or not isinstance(value, int) or value < 1
               for value in values):
            raise ValueError("connection and request limits must be positive integers")
        if retry_after <= 0:
            raise ValueError("retry_after must be positive")
        self.max_connections = max_connections
        self.max_inflight = max_inflight
        self.prelogin_per_ip = prelogin_per_ip
        self.per_session = per_session
        self.retry_after = float(retry_after)
        self._lock = threading.Lock()
        self._connections = 0
        self._inflight = 0
        self._prelogin_by_ip = {}
        self._by_session = {}

    def acquire(self, client_ip):
        """Reserve a global and pre-login slot; return (lease, reason)."""
        with self._lock:
            if self._connections >= self.max_connections:
                return None, "global_connection_limit"
            if self._prelogin_by_ip.get(client_ip, 0) >= self.prelogin_per_ip:
                return None, "prelogin_ip_limit"
            self._connections += 1
            self._prelogin_by_ip[client_ip] = self._prelogin_by_ip.get(client_ip, 0) + 1
            return ConnectionLease(self, client_ip), None

    def try_begin_request(self):
        """Reserve an in-flight request slot, or return False when saturated."""
        with self._lock:
            if self._inflight >= self.max_inflight:
                return False
            self._inflight += 1
            return True

    def end_request(self):
        with self._lock:
            if self._inflight <= 0:
                raise RuntimeError("no in-flight request slot to release")
            self._inflight -= 1

    def _bind_session(self, lease, session_token):
        if not isinstance(session_token, str) or not session_token:
            raise ValueError("session_token must be a non-empty string")
        with self._lock:
            if lease._closed:
                return False
            if lease.session_token == session_token:
                return True
            if self._by_session.get(session_token, 0) >= self.per_session:
                return False
            if lease.session_token is None:
                self._decrement(self._prelogin_by_ip, lease.client_ip)
            else:
                self._decrement(self._by_session, lease.session_token)
            self._by_session[session_token] = self._by_session.get(session_token, 0) + 1
            lease.session_token = session_token
            return True

    def _release(self, lease):
        with self._lock:
            if lease._closed:
                return
            lease._closed = True
            self._connections -= 1
            if lease.session_token is None:
                self._decrement(self._prelogin_by_ip, lease.client_ip)
            else:
                self._decrement(self._by_session, lease.session_token)

    @staticmethod
    def _decrement(counter, key):
        remaining = counter.get(key, 0) - 1
        if remaining <= 0:
            counter.pop(key, None)
        else:
            counter[key] = remaining

    def snapshot(self):
        """Return a copy of counts for diagnostics and tests."""
        with self._lock:
            return {
                "connections": self._connections,
                "inflight": self._inflight,
                "prelogin_by_ip": dict(self._prelogin_by_ip),
                "by_session": dict(self._by_session),
            }
