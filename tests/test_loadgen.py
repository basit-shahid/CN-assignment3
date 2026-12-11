"""Focused checks for load-generator retry behavior."""

import random
import unittest
from unittest.mock import AsyncMock, patch

from loadgen.student import resume_with_backoff


class FakeClient:
    def __init__(self, response):
        self.response = response
        self.closed = False

    async def request(self, message):
        return self.response

    async def close(self):
        self.closed = True


class ResumeBackoffTests(unittest.IsolatedAsyncioTestCase):
    async def test_busy_responses_retry_until_resume_succeeds(self):
        clients = [
            FakeClient({"type": "BUSY"}),
            FakeClient({"type": "BUSY"}),
            FakeClient({"type": "RESUME_OK", "next_seq": 4}),
        ]
        delays = []

        async def fake_sleep(delay):
            delays.append(delay)

        with patch(
            "loadgen.student.AsyncExamClient.connect",
            new=AsyncMock(side_effect=clients),
        ) as connect, patch("loadgen.student.asyncio.sleep", new=fake_sleep):
            client, response, attempts = await resume_with_backoff(
                "127.0.0.1", 9000, "test-token", random.Random(7),
                max_attempts=3, base_delay=0.1, max_delay=0.4,
            )

        self.assertEqual(response["type"], "RESUME_OK")
        self.assertEqual(response["next_seq"], 4)
        self.assertIs(client, clients[2])
        self.assertEqual(attempts, 3)
        self.assertEqual(connect.await_count, 3)
        self.assertTrue(clients[0].closed)
        self.assertTrue(clients[1].closed)
        self.assertEqual(len(delays), 2)
        self.assertTrue(all(0 < delay <= 0.4 for delay in delays))

    async def test_connection_error_is_retried(self):
        client = FakeClient({"type": "RESUME_OK", "next_seq": 2})
        delays = []

        async def fake_sleep(delay):
            delays.append(delay)

        with patch(
            "loadgen.student.AsyncExamClient.connect",
            new=AsyncMock(side_effect=[OSError("temporary outage"), client]),
        ) as connect, patch("loadgen.student.asyncio.sleep", new=fake_sleep):
            resumed_client, response, attempts = await resume_with_backoff(
                "127.0.0.1", 9000, "test-token", random.Random(3),
                max_attempts=2,
            )

        self.assertIs(resumed_client, client)
        self.assertEqual(response["type"], "RESUME_OK")
        self.assertEqual(attempts, 2)
        self.assertEqual(connect.await_count, 2)
        self.assertEqual(len(delays), 1)


if __name__ == "__main__":
    unittest.main()
