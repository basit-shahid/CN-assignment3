import asyncio
import unittest
from pathlib import Path

from exam.limits import Limits
from exam.protocol import FrameDecoder, encode_message
from exam.server_async import AsyncExamTCPServer


class AsyncServerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db_path = Path(__file__).resolve().parent / ".test_async_server.sqlite3"
        self._remove_database_files()
        self.server = AsyncExamTCPServer(
            host="127.0.0.1", port=0, db_path=self.db_path,
            metrics_path=None, exam_duration_seconds=100,
            limits=Limits(max_connections=10, max_inflight=10,
                          prelogin_per_ip=10, per_session=1),
            batch_window_seconds=0.01, header_timeout_seconds=0.1,
        )
        self.clients = []

    async def asyncSetUp(self):
        self.host, self.port = await self.server.start()

    async def asyncTearDown(self):
        for writer in self.clients:
            writer.close()
        await self.server.close()
        self._remove_database_files()

    def _remove_database_files(self):
        for suffix in ("", "-wal", "-shm"):
            path = Path(str(self.db_path) + suffix)
            if path.exists():
                path.unlink()

    async def _connect(self):
        reader, writer = await asyncio.open_connection(self.host, self.port)
        self.clients.append(writer)
        return reader, writer, FrameDecoder()

    async def _request(self, reader, writer, decoder, message):
        writer.write(encode_message(message))
        await writer.drain()
        return await self._receive(reader, decoder)

    async def _receive(self, reader, decoder):
        while True:
            data = await asyncio.wait_for(reader.read(4096), timeout=2)
            if not data:
                raise ConnectionError("async server closed connection unexpectedly")
            messages = decoder.feed(data)
            if messages:
                return messages[0]

    async def test_login_save_retry_resume_and_submit(self):
        reader, writer, decoder = await self._connect()
        login = await self._request(reader, writer, decoder, {
            "type": "LOGIN", "student_id": "async-student",
            "password": "exam-demo",
        })
        self.assertEqual(login["type"], "LOGIN_OK")
        token = login["token"]

        paper = await self._request(reader, writer, decoder, {"type": "GET_PAPER"})
        self.assertEqual(paper["type"], "PAPER")
        saved = await self._request(reader, writer, decoder, {
            "type": "SAVE", "seq": 1, "qid": "q1", "answer": "async answer",
        })
        retried = await self._request(reader, writer, decoder, {
            "type": "SAVE", "seq": 1, "qid": "q1", "answer": "async answer",
        })
        self.assertEqual(saved["type"], "ACK")
        self.assertEqual(retried["type"], "ACK")
        self.assertEqual(len(self.server.store.load_answers(token)), 1)

        writer.close()
        await writer.wait_closed()
        resume_reader, resume_writer, resume_decoder = await self._connect()
        resumed = await self._request(resume_reader, resume_writer, resume_decoder, {
            "type": "RESUME", "token": token,
        })
        self.assertEqual(resumed["type"], "RESUME_OK")
        self.assertEqual(resumed["saved_qids"], ["q1"])
        self.assertEqual(resumed["next_seq"], 2)
        submitted = await self._request(resume_reader, resume_writer, resume_decoder, {
            "type": "SUBMIT", "seq": 2,
        })
        self.assertTrue(submitted["final"])

    async def test_second_connection_for_same_session_gets_busy(self):
        reader, writer, decoder = await self._connect()
        login = await self._request(reader, writer, decoder, {
            "type": "LOGIN", "student_id": "same-session",
            "password": "exam-demo",
        })
        second_reader, second_writer, second_decoder = await self._connect()
        second_writer.write(encode_message({"type": "RESUME", "token": login["token"]}))
        await second_writer.drain()
        response = await self._receive(second_reader, second_decoder)
        self.assertEqual(response["type"], "BUSY")
        self.assertGreater(response["retry_after"], 0)

    async def test_partial_frame_hits_absolute_header_timeout(self):
        reader, writer, decoder = await self._connect()
        writer.write(b"\x00\x00")
        await writer.drain()
        response = await self._receive(reader, decoder)
        self.assertEqual(response["type"], "ERROR")
        self.assertEqual(response["code"], "READ_TIMEOUT")


if __name__ == "__main__":
    unittest.main()
