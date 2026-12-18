"""V1 exam server: one worker thread for each TCP connection.

This is a small teaching implementation. It uses a demo password and is not
production authentication. Both server models will share the same protocol,
session manager, SQLite store, and metrics components.
"""

import argparse
import socket
import sqlite3
import threading
import time
from pathlib import Path

from .config import (
    HEADER_TIMEOUT_SECONDS,
    LISTEN_BACKLOG,
    READ_TIMEOUT_SECONDS,
    TCP_KEEPALIVE_DEFAULT,
    TCP_KEEPALIVE_COUNT,
    TCP_KEEPALIVE_IDLE_SECONDS,
    TCP_KEEPALIVE_INTERVAL_SECONDS,
    TCP_NODELAY_DEFAULT,
    MAX_CONNECTIONS,
    MAX_INFLIGHT_REQUESTS,
    PER_SESSION_CONNECTION_LIMIT,
    PRELOGIN_PER_IP_LIMIT,
)
from .metrics import Metrics
from .limits import Limits
from .paper import padded_paper
from .protocol import FrameDecoder, ProtocolError, encode_message
from .session import ExamClosed, SessionManager
from .store import SequenceError, SessionClosed, SessionNotFound, Store, StoreError


HOST = "127.0.0.1"
PORT = 9000
DATABASE_PATH = "exam.db"
METRICS_PATH = Path("logs") / "threaded_metrics.csv"
EXAM_DURATION_SECONDS = 2 * 60 * 60

# Demo-only credential so the LOGIN protocol can be exercised. Replace this
# with real password-hash verification before any real deployment.
DEMO_PASSWORD = "exam-demo"

PAPER = [
    {"qid": "q1", "text": "What does TCP provide?"},
    {"qid": "q2", "text": "Why does an application protocol need message framing?"},
    {"qid": "q3", "text": "What is the purpose of an ACK?"},
]


class ExamTCPServer:
    """Thread-per-connection server using the shared exam components."""

    def __init__(
        self,
        host=HOST,
        port=PORT,
        db_path=DATABASE_PATH,
        metrics_path=METRICS_PATH,
        exam_duration_seconds=EXAM_DURATION_SECONDS,
        paper=None,
        demo_password=DEMO_PASSWORD,
        limits=None,
        header_timeout_seconds=HEADER_TIMEOUT_SECONDS,
        listen_backlog=LISTEN_BACKLOG,
        tcp_nodelay=TCP_NODELAY_DEFAULT,
        tcp_keepalive=TCP_KEEPALIVE_DEFAULT,
        send_buffer_bytes=None,
        receive_buffer_bytes=None,
        read_timeout_seconds=READ_TIMEOUT_SECONDS,
        keepalive_idle_seconds=TCP_KEEPALIVE_IDLE_SECONDS,
        keepalive_interval_seconds=TCP_KEEPALIVE_INTERVAL_SECONDS,
        keepalive_count=TCP_KEEPALIVE_COUNT,
    ):
        self.host = host
        self.port = port
        self.metrics_path = Path(metrics_path) if metrics_path is not None else None
        self.paper = PAPER if paper is None else paper
        self.demo_password = demo_password
        if header_timeout_seconds <= 0:
            raise ValueError("header_timeout_seconds must be positive")
        self.header_timeout_seconds = float(header_timeout_seconds)
        if listen_backlog < 1:
            raise ValueError("listen_backlog must be at least 1")
        if send_buffer_bytes is not None and send_buffer_bytes < 1:
            raise ValueError("send_buffer_bytes must be positive when set")
        if receive_buffer_bytes is not None and receive_buffer_bytes < 1:
            raise ValueError("receive_buffer_bytes must be positive when set")
        if min(read_timeout_seconds, keepalive_idle_seconds,
               keepalive_interval_seconds, keepalive_count) < 1:
            raise ValueError("read timeout and keep-alive values must be positive")
        self.listen_backlog = listen_backlog
        self.tcp_nodelay = bool(tcp_nodelay)
        self.tcp_keepalive = bool(tcp_keepalive)
        self.send_buffer_bytes = send_buffer_bytes
        self.receive_buffer_bytes = receive_buffer_bytes
        self.read_timeout_seconds = read_timeout_seconds
        self.keepalive_idle_seconds = keepalive_idle_seconds
        self.keepalive_interval_seconds = keepalive_interval_seconds
        self.keepalive_count = keepalive_count

        self.store = Store(db_path)
        self.sessions = SessionManager(self.store, exam_duration_seconds)
        self.metrics = Metrics()
        self.limits = limits or Limits()

        self._stop_event = threading.Event()
        self._workers_lock = threading.Lock()
        self._workers = set()
        self._listener = None

    def _make_listener(self):
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((self.host, self.port))
        listener.listen(self.listen_backlog)
        listener.settimeout(0.25)
        return listener

    def serve_forever(self):
        """Accept connections and start one handler thread for each client."""
        if self._listener is not None:
            raise RuntimeError("server is already running")

        self._listener = self._make_listener()
        actual_host, actual_port = self._listener.getsockname()[:2]
        if self.metrics_path is not None:
            self.metrics.start_csv_writer(self.metrics_path)

        print("Exam server listening on {}:{}".format(actual_host, actual_port))
        try:
            while not self._stop_event.is_set():
                try:
                    client_socket, address = self._listener.accept()
                except socket.timeout:
                    continue
                except OSError:
                    if self._stop_event.is_set():
                        break
                    raise

                if self._stop_event.is_set():
                    client_socket.close()
                    break

                self.metrics.increment("connections_accepted")
                client_ip = address[0]
                lease, reason = self.limits.acquire(client_ip)
                if lease is None:
                    self.metrics.increment("connections_rejected")
                    try:
                        self._send(client_socket, {
                            "type": "BUSY",
                            "retry_after": self.limits.retry_after,
                            "reason": reason,
                        })
                    except OSError:
                        pass
                    finally:
                        client_socket.close()
                    continue
                worker = threading.Thread(
                    target=self._handle_client,
                    args=(client_socket, address, lease),
                    name="exam-client-{}:{}".format(*address[:2]),
                    daemon=True,
                )
                with self._workers_lock:
                    self._workers.add(worker)
                worker.start()
        finally:
            self.shutdown()

    def shutdown(self):
        """Stop accepting, let handlers finish, then close shared resources."""
        self._stop_event.set()
        listener = self._listener
        self._listener = None
        if listener is not None:
            try:
                # Closing a listening socket from another thread does not
                # reliably wake a thread blocked in accept() on Linux. An
                # explicit shutdown makes the accept loop observe an error
                # and lets serve_forever finish promptly.
                listener.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                listener.close()
            except OSError:
                pass

        current = threading.current_thread()
        with self._workers_lock:
            workers = list(self._workers)
        for worker in workers:
            if worker is not current:
                worker.join(timeout=self.read_timeout_seconds + 1)

        self.metrics.stop_csv_writer()
        self.store.close()

    def _set_client_options(self, client_socket):
        """Apply bounded reads and guarded TCP options to one client socket."""
        client_socket.settimeout(self.read_timeout_seconds)
        client_socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY,
                                  int(self.tcp_nodelay))
        client_socket.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE,
                                  int(self.tcp_keepalive))
        if self.send_buffer_bytes is not None:
            client_socket.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF,
                                     self.send_buffer_bytes)
        if self.receive_buffer_bytes is not None:
            client_socket.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF,
                                     self.receive_buffer_bytes)

        # Names vary by OS and Python build, so only set supported options.
        keepalive_options = (
            ("TCP_KEEPIDLE", self.keepalive_idle_seconds),
            ("TCP_KEEPINTVL", self.keepalive_interval_seconds),
            ("TCP_KEEPCNT", self.keepalive_count),
        ) if self.tcp_keepalive else ()
        for option_name, value in keepalive_options:
            option = getattr(socket, option_name, None)
            if option is not None:
                try:
                    client_socket.setsockopt(socket.IPPROTO_TCP, option, value)
                except OSError:
                    # SO_KEEPALIVE still works if a platform rejects tuning.
                    pass

    def _handle_client(self, client_socket, address, lease):
        """Read framed requests and send one framed response per request."""
        decoder = FrameDecoder()
        session_token = None
        connected_at = time.perf_counter()
        try:
            self._set_client_options(client_socket)
            frame_started_at = None
            while not self._stop_event.is_set():
                read_timeout = self.read_timeout_seconds
                if decoder.pending_bytes:
                    remaining_frame_time = (
                        self.header_timeout_seconds
                        - (time.monotonic() - frame_started_at)
                    )
                    if remaining_frame_time <= 0:
                        self.metrics.increment("header_timeouts")
                        self._send(client_socket, {
                            "type": "ERROR", "code": "READ_TIMEOUT",
                            "msg": "incomplete frame timed out",
                        })
                        break
                    read_timeout = min(read_timeout, remaining_frame_time)
                client_socket.settimeout(read_timeout)
                try:
                    data = client_socket.recv(4096)
                except socket.timeout:
                    has_partial_frame = bool(decoder.pending_bytes)
                    self.metrics.increment("header_timeouts" if has_partial_frame
                                           else "read_timeouts")
                    if has_partial_frame:
                        try:
                            self._send(client_socket, {
                                "type": "ERROR", "code": "READ_TIMEOUT",
                                "msg": "incomplete frame timed out",
                            })
                        except OSError:
                            pass
                    break
                if not data:
                    break

                try:
                    messages = decoder.feed(data)
                except ProtocolError:
                    self.metrics.increment("protocol_errors")
                    self._send(client_socket, {"type": "ERROR", "code": "BAD_FRAME",
                                               "msg": "invalid protocol frame"})
                    break

                if decoder.pending_bytes:
                    if frame_started_at is None or messages:
                        frame_started_at = time.monotonic()
                else:
                    frame_started_at = None

                for message in messages:
                    started_at = time.perf_counter()
                    self.metrics.increment("requests_" + message["type"])
                    if not self.limits.try_begin_request():
                        self.metrics.increment("requests_rejected_inflight")
                        response = {"type": "BUSY",
                                    "retry_after": self.limits.retry_after}
                    else:
                        try:
                            response, new_token = self._handle_message(
                                message, session_token, lease
                            )
                            if new_token is not None:
                                session_token = new_token
                        except (ExamClosed, SessionClosed, SequenceError,
                                SessionNotFound, StoreError, sqlite3.Error,
                                ValueError, TypeError) as exc:
                            response = self._error_response(exc)
                        finally:
                            self.limits.end_request()
                    self.metrics.observe_latency(
                        "request", time.perf_counter() - started_at
                    )
                    try:
                        self._send(client_socket, response)
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        return
        except (ConnectionResetError, BrokenPipeError, OSError):
            self.metrics.increment("connection_errors")
        finally:
            self.metrics.increment("connections_closed")
            lease.close()
            self.metrics.observe_latency(
                "connection", time.perf_counter() - connected_at
            )
            try:
                client_socket.close()
            except OSError:
                pass
            with self._workers_lock:
                self._workers.discard(threading.current_thread())
            print("Client disconnected: {}".format(address))

    def _handle_message(self, message, session_token, lease):
        """Map one protocol request to shared session/storage operations."""
        message_type = message["type"]

        if message_type == "LOGIN":
            if session_token is not None:
                raise ValueError("connection already has a session")
            student_id = message.get("student_id")
            password = message.get("password")
            if not isinstance(student_id, str) or not student_id.strip():
                raise ValueError("student_id is required")
            if password != self.demo_password:
                return ({"type": "ERROR", "code": "LOGIN_FAILED",
                         "msg": "invalid student ID or password"}, None)
            result = self.sessions.create(student_id)
            if not lease.bind_session(result["token"]):
                return ({"type": "BUSY",
                         "retry_after": self.limits.retry_after}, None)
            return ({"type": "LOGIN_OK", **result}, result["token"])

        if message_type == "RESUME":
            token = message.get("token")
            if not isinstance(token, str) or not token:
                raise ValueError("token is required")
            result = self.sessions.resume(token)
            if not lease.bind_session(token):
                return ({"type": "BUSY",
                         "retry_after": self.limits.retry_after}, None)
            return ({"type": "RESUME_OK", **result}, token)

        if message_type == "GET_PAPER":
            self._require_session(session_token)
            return ({"type": "PAPER", "questions": self.paper}, None)

        if message_type == "SAVE":
            token = self._require_session(session_token)
            if "answer" not in message:
                raise ValueError("answer is required")
            result = self.sessions.save(
                token, message.get("seq"), message.get("qid"), message.get("answer")
            )
            return ({"type": "ACK", "seq": result["seq"],
                     "remaining": result["remaining"]}, None)

        if message_type == "HEARTBEAT":
            token = self._require_session(session_token)
            result = self.sessions.heartbeat(token)
            return ({"type": "ACK", "remaining": result["remaining"]}, None)

        if message_type == "SUBMIT":
            token = self._require_session(session_token)
            result = self.sessions.submit(token, message.get("seq"))
            return ({"type": "ACK", "seq": result["seq"],
                     "remaining": result["remaining"], "final": True}, None)

        return ({"type": "ERROR", "code": "UNKNOWN_TYPE",
                 "msg": "unsupported message type"}, None)

    @staticmethod
    def _require_session(session_token):
        if session_token is None:
            raise ValueError("login or resume is required first")
        return session_token

    @staticmethod
    def _error_response(error):
        if isinstance(error, SequenceError):
            response = {"type": "ERROR", "code": "BAD_SEQUENCE", "msg": str(error)}
            if error.expected is not None:
                response["expected"] = error.expected
            return response
        if isinstance(error, ExamClosed):
            return {"type": "ERROR", "code": "EXAM_CLOSED", "msg": str(error)}
        if isinstance(error, SessionClosed):
            return {"type": "ERROR", "code": "EXAM_CLOSED", "msg": str(error)}
        if isinstance(error, SessionNotFound):
            return {"type": "ERROR", "code": "SESSION_NOT_FOUND", "msg": str(error)}
        if isinstance(error, (StoreError, sqlite3.Error)):
            return {"type": "ERROR", "code": "STORAGE_ERROR",
                    "msg": "request could not be stored"}
        return {"type": "ERROR", "code": "INVALID_REQUEST", "msg": str(error)}

    @staticmethod
    def _send(client_socket, message):
        client_socket.sendall(encode_message(message))


def main():
    parser = argparse.ArgumentParser(description="Thread-per-connection exam TCP server")
    parser.add_argument("--host", default=HOST)
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--db-path", default=DATABASE_PATH)
    parser.add_argument("--metrics-path", default=str(METRICS_PATH))
    parser.add_argument("--no-metrics", action="store_true")
    parser.add_argument("--exam-duration", type=float, default=EXAM_DURATION_SECONDS)
    parser.add_argument("--demo-password", default=DEMO_PASSWORD)
    parser.add_argument("--header-timeout-seconds", type=float,
                        default=HEADER_TIMEOUT_SECONDS)
    parser.add_argument("--backlog", type=int, default=LISTEN_BACKLOG,
                        help="requested TCP listen backlog (default: %(default)s)")
    parser.add_argument("--tcp-nodelay", choices=("on", "off"),
                        default="on" if TCP_NODELAY_DEFAULT else "off")
    parser.add_argument("--tcp-keepalive", choices=("on", "off"),
                        default="on" if TCP_KEEPALIVE_DEFAULT else "off")
    parser.add_argument("--send-buffer-bytes", type=int)
    parser.add_argument("--receive-buffer-bytes", type=int)
    parser.add_argument("--read-timeout-seconds", type=int,
                        default=READ_TIMEOUT_SECONDS)
    parser.add_argument("--keepalive-idle-seconds", type=int,
                        default=TCP_KEEPALIVE_IDLE_SECONDS)
    parser.add_argument("--keepalive-interval-seconds", type=int,
                        default=TCP_KEEPALIVE_INTERVAL_SECONDS)
    parser.add_argument("--keepalive-count", type=int, default=TCP_KEEPALIVE_COUNT)
    parser.add_argument("--max-connections", type=int, default=MAX_CONNECTIONS)
    parser.add_argument("--max-inflight", type=int, default=MAX_INFLIGHT_REQUESTS)
    parser.add_argument("--prelogin-per-ip", type=int, default=PRELOGIN_PER_IP_LIMIT)
    parser.add_argument("--per-session", type=int, default=PER_SESSION_CONNECTION_LIMIT)
    parser.add_argument("--paper-pad-bytes", type=int, default=0,
                        help="pad the question paper to study large downloads")
    args = parser.parse_args()
    if args.backlog < 1:
        parser.error("--backlog must be at least 1")
    if (args.header_timeout_seconds <= 0
            or (args.send_buffer_bytes is not None and args.send_buffer_bytes < 1)
            or (args.receive_buffer_bytes is not None
                and args.receive_buffer_bytes < 1)
            or min(args.read_timeout_seconds, args.keepalive_idle_seconds,
                   args.keepalive_interval_seconds, args.keepalive_count) < 1):
        parser.error("timeouts, keep-alive values, and supplied buffers must be positive")
    server = ExamTCPServer(
        host=args.host,
        port=args.port,
        db_path=args.db_path,
        metrics_path=None if args.no_metrics else args.metrics_path,
        exam_duration_seconds=args.exam_duration,
        demo_password=args.demo_password,
        limits=Limits(args.max_connections, args.max_inflight,
                      args.prelogin_per_ip, args.per_session),
        paper=padded_paper(PAPER, args.paper_pad_bytes),
        header_timeout_seconds=args.header_timeout_seconds,
        listen_backlog=args.backlog,
        tcp_nodelay=args.tcp_nodelay == "on",
        tcp_keepalive=args.tcp_keepalive == "on",
        send_buffer_bytes=args.send_buffer_bytes,
        receive_buffer_bytes=args.receive_buffer_bytes,
        read_timeout_seconds=args.read_timeout_seconds,
        keepalive_idle_seconds=args.keepalive_idle_seconds,
        keepalive_interval_seconds=args.keepalive_interval_seconds,
        keepalive_count=args.keepalive_count,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopping exam server")
        server.shutdown()


if __name__ == "__main__":
    main()
