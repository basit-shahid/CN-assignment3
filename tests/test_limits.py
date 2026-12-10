import unittest

from exam.limits import Limits


class LimitsTests(unittest.TestCase):
    def test_40_clients_from_one_ip_fit_loose_prelogin_limit(self):
        limits = Limits(max_connections=100, prelogin_per_ip=64)
        leases = []
        for _ in range(40):
            lease, reason = limits.acquire("192.0.2.10")
            self.assertIsNone(reason)
            self.assertIsNotNone(lease)
            leases.append(lease)
        self.assertEqual(limits.snapshot()["prelogin_by_ip"]["192.0.2.10"], 40)
        for lease in leases:
            lease.close()
        self.assertEqual(limits.snapshot()["connections"], 0)

    def test_per_ip_and_global_caps_reject_new_connections(self):
        limits = Limits(max_connections=2, prelogin_per_ip=1)
        first, reason = limits.acquire("192.0.2.1")
        self.assertIsNotNone(first)
        self.assertEqual(limits.acquire("192.0.2.1"), (None, "prelogin_ip_limit"))
        second, reason = limits.acquire("192.0.2.2")
        self.assertIsNotNone(second)
        self.assertEqual(limits.acquire("192.0.2.3"),
                         (None, "global_connection_limit"))
        first.close()
        second.close()

    def test_authenticated_connections_move_out_of_prelogin_bucket(self):
        limits = Limits(prelogin_per_ip=1, per_session=1)
        first, _ = limits.acquire("198.51.100.4")
        self.assertTrue(first.bind_session("token-a"))
        second, reason = limits.acquire("198.51.100.4")
        self.assertIsNone(reason)
        self.assertTrue(second.bind_session("token-b"))
        self.assertEqual(limits.snapshot()["prelogin_by_ip"], {})
        first.close()
        second.close()

    def test_same_session_connection_cap(self):
        limits = Limits(prelogin_per_ip=10, per_session=1)
        first, _ = limits.acquire("203.0.113.8")
        second, _ = limits.acquire("203.0.113.8")
        self.assertTrue(first.bind_session("session-1"))
        self.assertFalse(second.bind_session("session-1"))
        self.assertEqual(limits.snapshot()["by_session"]["session-1"], 1)
        first.close()
        second.close()

    def test_inflight_limit_releases_slots(self):
        limits = Limits(max_inflight=1)
        self.assertTrue(limits.try_begin_request())
        self.assertFalse(limits.try_begin_request())
        limits.end_request()
        self.assertTrue(limits.try_begin_request())
        limits.end_request()

    def test_lease_close_is_idempotent(self):
        limits = Limits()
        lease, _ = limits.acquire("127.0.0.1")
        lease.close()
        lease.close()
        self.assertEqual(limits.snapshot()["connections"], 0)


if __name__ == "__main__":
    unittest.main()
