"""Unit tests for archive state and missing-data distinctions; no I/O or traffic."""
import unittest
from collections import Counter

from evidence_archive import classify, clock_checks, db_stats, legal_metrics, state


class ArchiveEvidenceTests(unittest.TestCase):
    def test_timeout_phase_from_positive_or_explicit_null_evidence(self):
        timeout = {'status': 'timeout', 'queue': 'L'}
        self.assertEqual(classify(timeout), 'unresolved')
        self.assertEqual(classify(dict(timeout, t_disp=None)), 'undispatched_queue_timeout')
        self.assertEqual(classify(dict(timeout, t_disp=1700000100.0)), 'post_dispatch_timeout_failure')
        self.assertEqual(classify(dict(timeout, t_disp=None, t_thread=1700000100.0)), 'post_dispatch_timeout_failure')
        self.assertEqual(classify(dict(timeout, t_disp=0)), 'unresolved')
        self.assertEqual(classify(dict(timeout, t_disp=None, db_ms=-1)), 'unresolved')
        self.assertEqual(classify(dict(timeout, status='error', t_disp=1700000100.0)), 'post_dispatch_timeout_failure')
        self.assertEqual(classify(dict(timeout, status='error', t_disp=None)), 'unresolved')

    def test_recorded_success_does_not_make_db_duration_known(self):
        legacy = {'status': 'ok'}
        modern = {'status': 'ok', 'db_ms': 10.0}
        self.assertEqual(classify(legacy), 'completed_db_work')
        self.assertEqual(state(legacy, 'db_ms'), 'absent')
        self.assertEqual(state({'db_ms': None}, 'db_ms'), 'null')
        self.assertEqual(db_stats([legacy])['db_observed_seconds'], None)
        self.assertEqual(db_stats([legacy, modern])['db_observed_seconds'], .01)
        self.assertEqual(db_stats([legacy, modern])['db_complete_seconds'], None)
        self.assertEqual(db_stats([modern])['db_complete_seconds'], .01)
        self.assertEqual(db_stats([])['db_complete_seconds'], 0.)

    def test_invalid_client_time_preserves_completion_and_rate_bounds(self):
        metrics = legal_metrics([{'status': 'ok', 'e2e_ms': 50},
                                 {'status': 'ok', 'e2e_ms': -1},
                                 {'status': 'error', 'e2e_ms': 10}], 50)
        self.assertEqual(metrics['final_completion_rate'], 2/3)
        self.assertIsNone(metrics['on_time_rate'])
        self.assertIsNone(metrics['success_p99_ms'])
        self.assertEqual(metrics['on_time_rate_lower'], 1/3)
        self.assertEqual(metrics['on_time_rate_upper'], 2/3)
        self.assertEqual(metrics['observed_subset_success_p99_ms'], 50)
        self.assertIsNone(legal_metrics([], 50)['final_completion_rate'])

    def test_cross_clock_contradiction_does_not_change_proxy_wait_order(self):
        r = dict(t_send=100, e2e_ms=5, t_arr=99, t_disp=99.001, t_thread=99.002,
                 t_end=99.004, lat_ms=4, db_ms=1, status='ok')
        clocks = Counter()
        clock_checks(r, clocks)
        self.assertEqual(clocks['cross_send_after_arrival_violations'], 1)
        self.assertEqual(clocks['proxy_arrival_after_dispatch_violations'], 0)
        self.assertEqual(clocks['proxy_lat_vs_end_minus_arrival_violations'], 0)
        self.assertEqual(legal_metrics([r], 50)['success_p99_ms'], 5)


if __name__ == '__main__':
    unittest.main()
