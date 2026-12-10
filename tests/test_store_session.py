import unittest
import time
from pathlib import Path

from exam.metrics import Metrics
from exam.session import ExamClosed, SessionManager
from exam.store import SequenceError, Store


class StoreAndSessionTests(unittest.TestCase):
    def setUp(self):
        self.db_path = Path(__file__).resolve().parent / ".test_exam.sqlite3"
        self._remove_database_files()
        self.store = Store(self.db_path)
        self.sessions = SessionManager(self.store, duration_seconds=100)
        self.created = self.sessions.create("student-1", now=1000)
        self.token = self.created["token"]

    def tearDown(self):
        self.store.close()
        self._remove_database_files()

    def _remove_database_files(self):
        for suffix in ("", "-wal", "-shm"):
            path = Path(str(self.db_path) + suffix)
            if path.exists():
                path.unlink()

    def test_save_is_idempotent_and_returns_same_sequence(self):
        first = self.sessions.save(self.token, 1, "q1", "answer", now=1001)
        retry = self.sessions.save(self.token, 1, "q1", "answer", now=1002)
        self.assertFalse(first["duplicate"])
        self.assertTrue(retry["duplicate"])
        self.assertEqual(first["seq"], retry["seq"])
        self.assertEqual(len(self.store.load_answers(self.token)), 1)

    def test_sequence_reuse_with_different_answer_is_rejected(self):
        self.sessions.save(self.token, 1, "q1", "first", now=1001)
        with self.assertRaises(SequenceError):
            self.sessions.save(self.token, 1, "q1", "different", now=1002)

    def test_out_of_order_sequence_is_rejected(self):
        with self.assertRaises(SequenceError) as caught:
            self.sessions.save(self.token, 2, "q1", "answer", now=1001)
        self.assertEqual(caught.exception.expected, 1)

    def test_newer_save_updates_latest_answer(self):
        self.sessions.save(self.token, 1, "q1", "old", now=1001)
        self.sessions.save(self.token, 2, "q1", "new", now=1002)
        rows = self.store.load_answers(self.token)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["answer"], "new")
        self.assertEqual(rows[0]["seq"], 2)

    def test_batch_saves_share_transaction_and_keep_per_item_errors(self):
        results = self.store.save_answers_batch([
            {"token": self.token, "seq": 1, "qid": "q1",
             "answer": "saved", "now": 1001},
            {"token": self.token, "seq": 3, "qid": "q2",
             "answer": "out of order", "now": 1002},
        ])
        self.assertEqual(results[0]["duplicate"], False)
        self.assertIsInstance(results[1], SequenceError)
        self.assertEqual(self.store.get_session(self.token)["next_seq"], 2)
        self.assertEqual([row["qid"] for row in self.store.load_answers(self.token)],
                         ["q1"])

    def test_batch_accepts_sequential_saves_for_one_session(self):
        results = self.store.save_answers_batch([
            {"token": self.token, "seq": 1, "qid": "q1", "answer": "a", "now": 1001},
            {"token": self.token, "seq": 2, "qid": "q2", "answer": "b", "now": 1002},
        ])
        self.assertTrue(all(isinstance(result, dict) for result in results))
        self.assertEqual(self.store.get_session(self.token)["next_seq"], 3)
        self.assertEqual(len(self.store.load_answers(self.token)), 2)

    def test_recovery_after_database_reopen(self):
        self.sessions.save(self.token, 1, "q1", {"choice": "B"}, now=1001)
        self.store.close()
        self.store = Store(self.db_path)
        self.sessions = SessionManager(self.store, duration_seconds=100)
        state = self.sessions.resume(self.token, now=1002)
        self.assertEqual(state["saved_qids"], ["q1"])
        self.assertEqual(state["next_seq"], 2)
        self.assertEqual(state["remaining"], 98)
        self.assertEqual(self.store.load_answers(self.token)[0]["answer"],
                         {"choice": "B"})

    def test_resume_and_heartbeat_use_server_deadline(self):
        self.assertEqual(self.sessions.heartbeat(self.token, now=1010)["remaining"], 90)
        self.assertEqual(self.sessions.resume(self.token, now=1010)["remaining"], 90)

    def test_save_after_deadline_is_rejected(self):
        with self.assertRaises(ExamClosed):
            self.sessions.save(self.token, 1, "q1", "late", now=1100)

    def test_submit_is_idempotent(self):
        first = self.sessions.submit(self.token, 1, now=1001)
        retry = self.sessions.submit(self.token, 1, now=1002)
        self.assertTrue(first["final"])
        self.assertFalse(first["duplicate"])
        self.assertTrue(retry["duplicate"])
        self.assertTrue(self.sessions.resume(self.token, now=1003)["submitted"])

    def test_save_after_submission_is_rejected(self):
        self.sessions.submit(self.token, 1, now=1001)
        with self.assertRaises(ExamClosed):
            self.sessions.save(self.token, 2, "q1", "late", now=1002)


class MetricsTests(unittest.TestCase):
    def test_counters_and_latency_buckets(self):
        metrics = Metrics()
        metrics.increment("saved", 2)
        metrics.observe_latency("write", 0.004)
        snapshot = metrics.snapshot()
        self.assertEqual(snapshot["saved"], 2)
        self.assertEqual(snapshot["write_latency_observations"], 1)
        self.assertEqual(snapshot["latency_le_0.005"], 1)
        self.assertEqual(snapshot["latency_all"], 1)

    def test_csv_writer_emits_timestamped_metrics(self):
        path = Path(__file__).resolve().parent / ".test_metrics.csv"
        if path.exists():
            path.unlink()
        metrics = Metrics()
        metrics.increment("saved")
        metrics.start_csv_writer(path, interval_seconds=0.02)
        try:
            deadline = time.time() + 1
            while not path.exists() and time.time() < deadline:
                time.sleep(0.01)
        finally:
            metrics.stop_csv_writer()
        content = path.read_text(encoding="utf-8")
        self.assertIn("timestamp,metric,value", content)
        self.assertIn("saved,1", content)
        path.unlink()


if __name__ == "__main__":
    unittest.main()
