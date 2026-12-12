import socket
import threading
import time
import unittest
from pathlib import Path

from exam.limits import Limits
from exam.protocol import FrameDecoder
from exam.server_threaded import ExamTCPServer


class ThreadedServerLimitTests(unittest.TestCase):
    def setUp(self):
        self.db_path = Path(__file__).resolve().parent / ".test_server_limits.sqlite3"
        self._remove_database_files()
        self.client_sockets = []
        self.server = None
        self.server_thread = None

    def tearDown(self):
        for client in self.client_sockets:
            try:
                client.close()
            except OSError:
                pass
        if self.server is not None:
            self.server.shutdown()
        if self.server_thread is not None:
            self.server_thread.join(timeout=3)
            self.assertFalse(self.server_thread.is_alive(),
                             "server thread did not stop during teardown")
        self._remove_database_files()

    def _remove_database_files(self):
        for suffix in ("", "-wal", "-shm"):
            path = Path(str(self.db_path) + suffix)
            if path.exists():
                path.unlink()

    def _start_server(self, limits):
        self.server = ExamTCPServer(
            host="127.0.0.1", port=0, db_path=self.db_path,
            metrics_path=None, limits=limits, header_timeout_seconds=0.1,
        )
        self.server_thread = threading.Thread(target=self.server.serve_forever)
        self.server_thread.start()
        deadline = time.monotonic() + 3
        while self.server._listener is None and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertIsNotNone(self.server._listener, "server did not start")
        return self.server._listener.getsockname()[1]

    def _connect(self, port):
        client = socket.create_connection(("127.0.0.1", port), timeout=2)
        client.settimeout(2)
        self.client_sockets.append(client)
        return client

    def _read_message(self, client):
        decoder = FrameDecoder()
        while True:
            messages = decoder.feed(client.recv(4096))
            if messages:
                return messages[0]

    def test_global_connection_limit_returns_busy(self):
        port = self._start_server(Limits(max_connections=1, prelogin_per_ip=10))
        first = self._connect(port)
        deadline = time.monotonic() + 2
        while self.server.limits.snapshot()["connections"] < 1 and time.monotonic() < deadline:
            time.sleep(0.01)
        second = self._connect(port)
        response = self._read_message(second)
        self.assertEqual(response["type"], "BUSY")
        self.assertGreater(response["retry_after"], 0)
        self.assertEqual(response["reason"], "global_connection_limit")
        first.close()

    def test_prelogin_per_ip_limit_returns_busy(self):
        port = self._start_server(Limits(max_connections=10, prelogin_per_ip=1))
        first = self._connect(port)
        deadline = time.monotonic() + 2
        while self.server.limits.snapshot()["connections"] < 1 and time.monotonic() < deadline:
            time.sleep(0.01)
        second = self._connect(port)
        response = self._read_message(second)
        self.assertEqual(response["type"], "BUSY")
        self.assertGreater(response["retry_after"], 0)
        self.assertEqual(response["reason"], "prelogin_ip_limit")
        first.close()

    def test_partial_frame_hits_absolute_header_timeout(self):
        port = self._start_server(Limits())
        client = self._connect(port)
        client.sendall(b"\x00\x00")
        response = self._read_message(client)
        self.assertEqual(response["type"], "ERROR")
        self.assertEqual(response["code"], "READ_TIMEOUT")


if __name__ == "__main__":
    unittest.main()
