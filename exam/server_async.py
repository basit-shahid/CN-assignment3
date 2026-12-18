"""V3 exam server: asyncio streams with a dedicated SQLite save writer."""

import argparse
import asyncio
import socket
import sqlite3
import time
from pathlib import Path

from .async_writer import AsyncSaveWriter, WriterQueueFull
from .config import (
    HEADER_TIMEOUT_SECONDS,
    LISTEN_BACKLOG,
    MAX_FRAME_BYTES,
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
from .limits import Limits
from .paper import padded_paper
from .metrics import Metrics
from .protocol import FrameDecoder, ProtocolError, encode_message
from .session import ExamClosed, SessionManager
from .store import SequenceError, SessionClosed, SessionNotFound, Store, StoreError


HOST = "127.0.0.1"
PORT = 9001
DATABASE_PATH = "exam_async.db"
METRICS_PATH = Path("logs") / "async_metrics.csv"
EXAM_DURATION_SECONDS = 2 * 60 * 60
DEMO_PASSWORD = "exam-demo"
PAPER = [
    {"qid": "q1", "text": "What does TCP provide?"},
    {"qid": "q2", "text": "Why does an application protocol need message framing?"},
    {"qid": "q3", "text": "What is the purpose of an ACK?"},
]


class AsyncExamTCPServer:
    """Async connection handling backed by shared project components."""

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
        batch_window_seconds=0.005,
        max_batch_size=100,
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
        self.exam_duration_seconds = exam_duration_seconds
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
        self.limits = limits or Limits()
        self.db_path = db_path
        self.store = None
        self.sessions = None
        self.metrics = Metrics()
        self.batch_window_seconds = batch_window_seconds
        self.max_batch_size = max_batch_size
        self.save_writer = None
        self._listener = None
        self._client_tasks = set()
        self._client_writers = set()
        self._closed = False

    async def start(self):
        """Start listening and return the bound host and port."""
        if self._listener is not None:
            raise RuntimeError("server is already running")
        # SQLite schema creation and PRAGMA setup can touch disk, so do it
        # before accepting clients but outside the asyncio event loop.
        self.store = await asyncio.to_thread(Store, self.db_path)
        self.sessions = SessionManager(self.store, self.exam_duration_seconds)
        self.save_writer = AsyncSaveWriter(
            self.store, batch_window_seconds=self.batch_window_seconds,
            max_pending=self.limits.max_inflight,
            max_batch_size=self.max_batch_size,
        )
        if self.metrics_path is not None:
            self.metrics.start_csv_writer(self.metrics_path)
        try:
            self._listener = await asyncio.start_server(
                self._handle_client,
                self.host,
                self.port,
                backlog=self.listen_backlog,
                limit=MAX_FRAME_BYTES + 4,
            )
        except Exception:
            await self.close()
            raise
        address = self._listener.sockets[0].getsockname()
        return address[0], address[1]

    async def serve_forever(self):
        await self.start()
        address = self._listener.sockets[0].getsockname()
        print("Async exam server listening on {}:{}".format(address[0], address[1]))
        try:
            async with self._listener:
                await self._listener.serve_forever()
        finally:
            await self.close()

    async def close(self):
        """Stop accepts, close clients, drain saves, and close shared storage."""
        if self._closed:
            return
        self._closed = True
        if self._listener is not None:
            self._listener.close()
            await self._listener.wait_closed()
            self._listener = None

        for client_writer in list(self._client_writers):
            client_writer.close()
        tasks = [task for task in self._client_tasks
                 if task is not asyncio.current_task()]
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

        if self.save_writer is not None:
            await asyncio.to_thread(self.save_writer.close)
        await asyncio.to_thread(self.metrics.stop_csv_writer)
        if self.store is not None:
            await asyncio.to_thread(self.store.close)

    async def _handle_client(self, reader, writer):
        task = asyncio.current_task()
        if task is not None:
            self._client_tasks.add(task)
        self._client_writers.add(writer)
        peer = writer.get_extra_info("peername") or ("unknown", 0)
        client_ip = peer[0]
        lease, reason = self.limits.acquire(client_ip)
        self.metrics.increment("connections_accepted")
        if lease is None:
            self.metrics.increment("connections_rejected")
            try:
                await self._send(writer, {
                    "type": "BUSY", "retry_after": self.limits.retry_after,
                    "reason": reason,
                })
            except (ConnectionError, OSError):
                pass
            finally:
                writer.close()
                try:
                    await writer.wait_closed()
                except OSError:
                    pass
                self._client_writers.discard(writer)
                if task is not None:
                    self._client_tasks.discard(task)
            return

        connected_at = time.perf_counter()
        session_token = None
        decoder = FrameDecoder()
        frame_started_at = None
        self._set_client_options(writer)
        try:
            while True:
                read_timeout = self.read_timeout_seconds
                if frame_started_at is not None:
                    remaining_frame_time = (
                        self.header_timeout_seconds
                        - (time.monotonic() - frame_started_at)
                    )
                    if remaining_frame_time <= 0:
                        self.metrics.increment("header_timeouts")
                        await self._send(writer, {
                            "type": "ERROR", "code": "READ_TIMEOUT",
                            "msg": "incomplete frame timed out",
                        })
                        break
                    read_timeout = min(read_timeout, remaining_frame_time)
                try:
                    data = await asyncio.wait_for(reader.read(4096), timeout=read_timeout)
                except asyncio.TimeoutError:
                    has_partial_frame = frame_started_at is not None
                    self.metrics.increment("header_timeouts" if has_partial_frame
                                           else "read_timeouts")
                    if has_partial_frame:
                        await self._send(writer, {
                            "type": "ERROR", "code": "READ_TIMEOUT",
                            "msg": "incomplete frame timed out",
                        })
                    break
                if not data:
                    break

                try:
                    messages = decoder.feed(data)
                except ProtocolError:
                    self.metrics.increment("protocol_errors")
                    await self._send(writer, {
                        "type": "ERROR", "code": "BAD_FRAME",
                        "msg": "invalid protocol frame",
                    })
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
                            response, new_token = await self._handle_message(
                                message, session_token, lease
                            )
                            if new_token is not None:
                                session_token = new_token
                        except (ExamClosed, SessionClosed, SequenceError,
                                SessionNotFound, StoreError, sqlite3.Error,
                                ValueError, TypeError, WriterQueueFull) as exc:
                            response = self._error_response(exc)
                        finally:
                            self.limits.end_request()
                    self.metrics.observe_latency(
                        "request", time.perf_counter() - started_at
                    )
                    await self._send(writer, response)
        except (ConnectionError, OSError, asyncio.TimeoutError):
            self.metrics.increment("connection_errors")
        finally:
            lease.close()
            self.metrics.increment("connections_closed")
            self.metrics.observe_latency(
                "connection", time.perf_counter() - connected_at
            )
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass
            self._client_writers.discard(writer)
            if task is not None:
                self._client_tasks.discard(task)

    def _set_client_options(self, writer):
        client_socket = writer.get_extra_info("socket")
        if client_socket is None:
            return
        try:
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
                        pass
        except OSError:
            self.metrics.increment("socket_option_errors")

    async def _handle_message(self, message, session_token, lease):
        message_type = message["type"]

        if message_type == "LOGIN":
            if session_token is not None:
                raise ValueError("connection already has a session")
            student_id = message.get("student_id")
            if not isinstance(student_id, str) or not student_id.strip():
                raise ValueError("student_id is required")
            if message.get("password") != self.demo_password:
                return ({"type": "ERROR", "code": "LOGIN_FAILED",
                         "msg": "invalid student ID or password"}, None)
            result = await asyncio.to_thread(self.sessions.create, student_id)
            if not lease.bind_session(result["token"]):
                return ({"type": "BUSY", "retry_after": self.limits.retry_after}, None)
            return ({"type": "LOGIN_OK", **result}, result["token"])

        if message_type == "RESUME":
            token = message.get("token")
            if not isinstance(token, str) or not token:
                raise ValueError("token is required")
            result = await asyncio.to_thread(self.sessions.resume, token)
            if not lease.bind_session(token):
                return ({"type": "BUSY", "retry_after": self.limits.retry_after}, None)
            return ({"type": "RESUME_OK", **result}, token)

        if message_type == "GET_PAPER":
            self._require_session(session_token)
            return ({"type": "PAPER", "questions": self.paper}, None)

        if message_type == "SAVE":
            token = self._require_session(session_token)
            if "answer" not in message:
                raise ValueError("answer is required")
            row = await asyncio.to_thread(self.store.get_session, token)
            if row is None:
                raise SessionNotFound("unknown session")
            queued_at = time.time()
            remaining = SessionManager._remaining(row["deadline_at"], queued_at)
            if remaining <= 0 or row["submitted_at"] is not None:
                raise ExamClosed("exam is over or session is submitted")
            result = await self.save_writer.save(
                token, message.get("seq"), message.get("qid"),
                message["answer"], now=queued_at,
            )
            result["remaining"] = SessionManager._remaining(row["deadline_at"])
            return ({"type": "ACK", "seq": result["seq"],
                     "remaining": result["remaining"]}, None)

        if message_type == "HEARTBEAT":
            token = self._require_session(session_token)
            result = await asyncio.to_thread(self.sessions.heartbeat, token)
            return ({"type": "ACK", "remaining": result["remaining"]}, None)

        if message_type == "SUBMIT":
            token = self._require_session(session_token)
            result = await asyncio.to_thread(
                self.sessions.submit, token, message.get("seq")
            )
            return ({"type": "ACK", "seq": result["seq"],
                     "remaining": result["remaining"], "final": True}, None)

        return ({"type": "ERROR", "code": "UNKNOWN_TYPE",
                 "msg": "unsupported message type"}, None)

    @staticmethod
    def _require_session(session_token):
        if session_token is None:
            raise ValueError("login or resume is required first")
        return session_token

    def _error_response(self, error):
        if isinstance(error, SequenceError):
            response = {"type": "ERROR", "code": "BAD_SEQUENCE", "msg": str(error)}
            if error.expected is not None:
                response["expected"] = error.expected
            return response
        if isinstance(error, (ExamClosed, SessionClosed)):
            return {"type": "ERROR", "code": "EXAM_CLOSED", "msg": str(error)}
        if isinstance(error, SessionNotFound):
            return {"type": "ERROR", "code": "SESSION_NOT_FOUND", "msg": str(error)}
        if isinstance(error, WriterQueueFull):
            return {"type": "BUSY", "retry_after": self.limits.retry_after}
        if isinstance(error, (StoreError, sqlite3.Error)):
            return {"type": "ERROR", "code": "STORAGE_ERROR",
                    "msg": "request could not be stored"}
        return {"type": "ERROR", "code": "INVALID_REQUEST", "msg": str(error)}

    @staticmethod
    async def _send(writer, message):
        writer.write(encode_message(message))
        await writer.drain()


async def _run_server(args):
    server = AsyncExamTCPServer(
        host=args.host,
        port=args.port,
        db_path=args.db_path,
        metrics_path=None if args.no_metrics else args.metrics_path,
        exam_duration_seconds=args.exam_duration,
        demo_password=args.demo_password,
        limits=Limits(args.max_connections, args.max_inflight,
                      args.prelogin_per_ip, args.per_session),
        paper=padded_paper(PAPER, args.paper_pad_bytes),
        batch_window_seconds=args.batch_window_ms / 1000.0,
        max_batch_size=args.max_batch_size,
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
    await server.serve_forever()


def main():
    parser = argparse.ArgumentParser(description="Asyncio exam TCP server")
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
    parser.add_argument("--batch-window-ms", type=float, default=5.0,
                        help="group-commit window; 0 with --max-batch-size 1 is per-save flush")
    parser.add_argument("--max-batch-size", type=int, default=100)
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
    asyncio.run(_run_server(args))


if __name__ == "__main__":
    main()
