import asyncio
import unittest
from pathlib import Path

from exam.async_writer import AsyncSaveWriter
from exam.session import SessionManager
from exam.store import SequenceError, Store


class RecordingStore:
    """Test wrapper that records how many saves share each commit call."""

    def __init__(self, store):
        self.store = store
        self.batch_sizes = []

    def save_answers_batch(self, items):
        self.batch_sizes.append(len(items))
        return self.store.save_answers_batch(items)


class AsyncSaveWriterTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db_path = Path(__file__).resolve().parent / ".test_async_writer.sqlite3"
        self._remove_database_files()
        self.store = Store(self.db_path)
        self.sessions = SessionManager(self.store, duration_seconds=100)
        self.token = self.sessions.create("async-student", now=1000)["token"]
        self.recording_store = RecordingStore(self.store)
        self.writer = AsyncSaveWriter(
            self.recording_store, batch_window_seconds=0.03, max_batch_size=10
        )

    async def asyncTearDown(self):
        self.writer.close()
        self.store.close()
        self._remove_database_files()

    def _remove_database_files(self):
        for suffix in ("", "-wal", "-shm"):
            path = Path(str(self.db_path) + suffix)
            if path.exists():
                path.unlink()

    async def test_concurrent_saves_share_one_batch_and_commit_before_result(self):
        first, second = await asyncio.gather(
            self.writer.save(self.token, 1, "q1", "first", now=1001),
            self.writer.save(self.token, 2, "q2", "second", now=1002),
        )
        self.assertEqual(self.recording_store.batch_sizes, [2])
        self.assertEqual(first["next_seq"], 2)
        self.assertEqual(second["next_seq"], 3)
        recovered = self.store.load_answers(self.token)
        self.assertEqual({item["qid"] for item in recovered}, {"q1", "q2"})

    async def test_one_bad_request_does_not_fail_other_batch_item(self):
        results = await asyncio.gather(
            self.writer.save(self.token, 1, "q1", "valid", now=1001),
            self.writer.save(self.token, 3, "q3", "out of order", now=1002),
            return_exceptions=True,
        )
        self.assertEqual(self.recording_store.batch_sizes, [2])
        self.assertIsInstance(results[0], dict)
        self.assertIsInstance(results[1], SequenceError)
        self.assertEqual([row["qid"] for row in self.store.load_answers(self.token)],
                         ["q1"])

    async def test_close_drains_a_queued_save_before_stopping(self):
        pending = asyncio.create_task(
            self.writer.save(self.token, 1, "q1", "drain me", now=1001)
        )
        await asyncio.sleep(0)
        self.writer.close()
        result = await pending
        self.assertFalse(result["duplicate"])
        self.assertEqual(self.store.load_answers(self.token)[0]["answer"], "drain me")


if __name__ == "__main__":
    unittest.main()
