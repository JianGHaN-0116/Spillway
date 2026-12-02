"""Deterministic, in-memory tests for the benign Bouncer comparison."""

from dataclasses import asdict
import json
import unittest

from evidence_bouncer import BouncerAdmission, BouncerFairness, ServiceStats


FALLBACK = {False: (2, 1, 3), True: (6, 4, 8)}
EMPTY = {False: 0, True: 0}


class BouncerAdmissionTests(unittest.TestCase):
    def test_weighted_queue_wait_and_strict_or(self):
        bouncer = BouncerAdmission(4, window_seconds=1, fallback=FALLBACK)
        fifo = {False: 5, True: 3}
        equality = bouncer.decide('a', True, fifo, (11, 15), 0)
        self.assertEqual((equality.wait, equality.service_p50, equality.service_p90), (7, 4, 8))
        self.assertEqual((equality.p50, equality.p90), (11, 15))
        self.assertEqual(equality.queued, (5, 3))
        self.assertFalse(equality.proposed_reject)
        self.assertTrue(equality.accepted)
        for targets, expected in [((10, 15), (True, False)), ((11, 14), (False, True)),
                                  ((10, 14), (True, True))]:
            outcome = bouncer.decide('a', True, fifo, targets, 0)
            self.assertEqual((outcome.exceeds_p50, outcome.exceeds_p90), expected)
            self.assertTrue(outcome.proposed_reject)
            self.assertFalse(outcome.accepted)
            self.assertFalse(outcome.override)
        other_class = bouncer.predict(False, fifo, (8, 10), 0)
        self.assertEqual((other_class.p50, other_class.p90), (8, 10))
        self.assertFalse(other_class.proposed_reject)

    def test_exact_stats_and_rolling_publication_for_either_class(self):
        bouncer = BouncerAdmission(1, window_seconds=.1, fallback=FALLBACK, origin=.2)
        for index, duration in enumerate((200, 90, 80, 70, 60, 50, 40, 30, 20, 10)):
            bouncer.observe(False, duration, .2 + index / 1000)
        cold = bouncer.predict(False, EMPTY, (100, 100), .299)
        self.assertIsNone(cold.read_window)
        self.assertEqual((cold.service[0].source, cold.p50, cold.p90), ('fallback', 1, 3))

        # Completion at .3 belongs to write window 1, whether or not a decision
        # has already published window 0 at that exact timestamp.
        bouncer.observe(True, 10, .3)
        published = bouncer.predict(False, {False: 1, True: 1}, (100, 100), .3)
        self.assertEqual(published.read_window, 0)
        self.assertEqual(published.wait, 71)
        self.assertEqual((published.service_p50, published.service_p90), (50, 90))
        self.assertEqual(published.service[0].samples, 10)
        self.assertEqual(published.service[1].source, 'fallback')
        bouncer.observe(True, 13, .399)
        self.assertEqual(bouncer.predict(True, EMPTY, (100, 100), .399).p90, 8)
        second = bouncer.predict(True, EMPTY, (100, 100), .4)
        self.assertEqual(second.read_window, 1)
        self.assertEqual(second.service[0].source, 'fallback')
        self.assertEqual(second.service[1].stats, ServiceStats(11.5, 10, 13))
        self.assertEqual(second.service[1].samples, 2)
        # Skipping completed windows must never publish a stale write window.
        bouncer.observe(True, 999, .41)
        lull = bouncer.predict(True, EMPTY, (100, 100), 1000)
        self.assertEqual(lull.read_window, 9997)
        self.assertEqual(tuple(s.source for s in lull.service), ('fallback', 'fallback'))
        self.assertEqual((lull.p50, lull.p90), (4, 8))

    def test_no_arrivals_needed_to_rotate_windows(self):
        bouncer = BouncerAdmission(1, window_seconds=1, fallback=FALLBACK)
        bouncer.observe(True, 10, .9)
        bouncer.observe(True, 20, 1)
        self.assertEqual(bouncer.predict(True, EMPTY, (100, 100), 1).p90, 10)
        self.assertEqual(bouncer.predict(True, EMPTY, (100, 100), 2).p90, 20)
        self.assertEqual(bouncer.predict(True, EMPTY, (100, 100), 3).p90, 8)

    def test_aa_wraps_algorithm_one_and_records_final_outcomes(self):
        fairness = BouncerFairness('aa', 0, allowance=0)
        bouncer = BouncerAdmission(1, window_seconds=1, fallback=FALLBACK, fairness=fairness)
        bouncer.predict(True, EMPTY, (1, 2), 0)
        self.assertIsNone(fairness.last_decision)
        first = bouncer.decide(None, True, EMPTY, (1, 2), 0)
        self.assertTrue(first.proposed_reject and first.accepted and first.override)
        self.assertEqual(first.fairness.reason, 'aa_empty')
        second = bouncer.decide(None, True, EMPTY, (1, 2), 0)
        self.assertFalse(second.accepted)
        self.assertEqual(second.fairness.history_received, (0, 1))
        self.assertEqual(second.fairness.history_accepted, (0, 1))
        self.assertEqual(second.fairness.reason, 'aa_random_reject')
        self.assertEqual(json.loads(json.dumps(asdict(first)))['fairness']['reason'], 'aa_empty')

    def test_htu_only_overrides_underserved_reject_with_paper_probability(self):
        fairness = BouncerFairness('htu', 1, alpha=1)
        bouncer = BouncerAdmission(1, window_seconds=1, fallback=FALLBACK, fairness=fairness)
        self.assertTrue(bouncer.decide(None, False, EMPTY, (1, 3), 0).accepted)
        vulnerable = bouncer.decide(None, True, EMPTY, (1, 3), 0)
        self.assertTrue(vulnerable.override)
        self.assertEqual(vulnerable.fairness.probability, .5)
        balanced = bouncer.decide(None, True, EMPTY, (1, 3), 0)
        self.assertFalse(balanced.accepted)
        self.assertEqual(balanced.fairness.reason, 'htu_not_underserved')
        behind = bouncer.decide(None, True, EMPTY, (1, 3), 0)
        self.assertFalse(behind.accepted)
        self.assertEqual(behind.fairness.probability, .25)

    def test_statistics_and_timing_validation(self):
        with self.assertRaises(ValueError):
            ServiceStats.from_samples([])
        self.assertEqual(ServiceStats.from_samples((10, 2, 1, 4)), ServiceStats(4.25, 2, 10))
        bouncer = BouncerAdmission(1, window_seconds=1, fallback=FALLBACK)
        with self.assertRaises(ValueError):
            bouncer.observe(False, float('nan'), 1)
        bouncer.observe(False, .5, 0)
        with self.assertRaises(ValueError):
            bouncer.predict(False, {False: -1, True: 0}, (1, 2), 1)
        with self.assertRaises(ValueError):
            bouncer.predict(False, EMPTY, (2, 1), 1)
        bouncer.observe(False, 1, .9)
        self.assertEqual(bouncer.predict(False, EMPTY, (1, 2), 1).service[0].samples, 2)
        with self.assertRaises(ValueError):
            bouncer.observe(False, 1, .9)


if __name__ == '__main__':
    unittest.main()
