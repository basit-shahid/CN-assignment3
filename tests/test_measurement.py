import unittest

from experiments.load_measure import response_fairness


class FairnessTests(unittest.TestCase):
    def test_equal_client_weight_despite_different_request_counts(self):
        samples = [{"student_id": sid, "latency_seconds": latency}
                   for sid, latency in [("a", 1), ("a", 3), ("b", 2)]]
        self.assertAlmostEqual(response_fairness(samples, 2), 1)
        samples[-1]["latency_seconds"] = 6
        self.assertAlmostEqual(response_fairness(samples, 2), 0.8)

    def test_missing_client_has_no_index(self):
        self.assertIsNone(response_fairness([], 1))
