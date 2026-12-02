"""Bouncer Algorithms 1–3 for the benign PostgreSQL comparison (stdlib only).

Source: https://arxiv.org/html/2312.15123v1 (§§3–4 and Appendix A).
Only an Algorithm 1 SLO rejection can be overridden. Independent capacity
limits, request validity, and transport errors are outside this module. Create
fresh state per trial and use one decision call per eligible arrival, including
both baseline accepts and baseline rejects.
"""

from collections import Counter, deque
from dataclasses import asdict, dataclass
from fractions import Fraction
from math import isfinite
from random import Random
from statistics import mean


@dataclass(frozen=True)
class BouncerParameters:
    """Serializable settings; calibration_id is optional opaque provenance."""

    mode: str
    seed: int
    allowance: float = 0.01
    alpha: float = 0.1
    window_seconds: float = 1.0
    step_seconds: float = 0.01
    calibration_id: str | None = None


@dataclass(frozen=True)
class BouncerDecision:
    """One decision's audit data; count pairs are (transactional, analytical)."""

    now: float
    analytical: bool
    proposed_reject: bool
    accepted: bool
    overrode: bool
    reason: str
    window_first_tick: int
    window_tick: int
    history_received: tuple[int, int]
    history_accepted: tuple[int, int]
    probability: float | None
    random_draw: float | None


def _fraction(value, name):
    if type(value) is int:
        return Fraction(value)
    if type(value) is float and isfinite(value):
        # Decimal spelling avoids floor errors such as int(0.3 / 0.1) == 2.
        return Fraction(str(value))
    raise ValueError(f"{name} must be a finite int or float")


class BouncerFairness:
    """Serial streaming §4 adapter; modes: 'aa', 'htu', and 'base' (audit only).

    The paper leaves the bucket edge convention open. This adapter uses
    half-open buckets [i*step, (i+1)*step), anchored at caller clock zero.
    At time now (in seconds), keep the current bucket and N-1 earlier buckets,
    N = window_seconds / step_seconds (required to be an integer). The history
    can be shorter than a true trailing window by less than one step. The
    current arrival is excluded until its decision, but earlier arrivals at
    exactly the same timestamp count. Time must be nondecreasing. Use a fresh
    instance to restart the stream; idle gaps expire buckets, not RNG state.

    QT is fixed to the two query classes (analytical=False/True). The uid is an
    opaque integration field, not a grouping key, seed input, or deduplication
    key. Repeated calls always represent separate arrivals. No identity, cohort,
    or attack label is read. The window uses final admission decisions, not
    completions or baseline decisions. A parameter freeze does not freeze these
    rolling counts: updating them online is part of each source algorithm.
    """

    def __init__(self, mode, seed, *, allowance=0.01, alpha=0.1,
                 window_seconds=1.0, step_seconds=0.01, calibration_id=None):
        if type(mode) is not str or mode.lower() not in ('aa', 'htu', 'base'):
            raise ValueError("mode must be 'aa', 'htu', or 'base'")
        if type(seed) is not int:
            raise ValueError('seed must be an integer')
        if calibration_id is not None and type(calibration_id) is not str:
            raise ValueError('calibration_id must be a string or None')
        self._allowance = _fraction(allowance, 'allowance')
        self._alpha = _fraction(alpha, 'alpha')
        span = _fraction(window_seconds, 'window_seconds')
        self._step = _fraction(step_seconds, 'step_seconds')
        if not 0 <= self._allowance <= 1 or not 0 < self._alpha <= 1:
            raise ValueError('allowance must be in [0, 1] and alpha in (0, 1]')
        if span <= 0 or self._step <= 0:
            raise ValueError('window_seconds and step_seconds must be positive')
        ratio = span / self._step
        if ratio.denominator != 1:
            raise ValueError('window_seconds must be an integer multiple of step_seconds')
        self._n_ticks = ratio.numerator
        self._parameters = BouncerParameters(mode.lower(), seed, allowance, alpha,
                                              window_seconds, step_seconds,
                                              calibration_id)
        self._rng = Random(seed)
        # Only nonempty ticks are represented: (tick, received pair, accepted pair).
        self._buckets = deque()
        self._received = [0, 0]
        self._accepted = [0, 0]
        self._totals = [Counter(), Counter()]
        self._branches = [Counter(), Counter()]
        self._last_time = None
        self._last_decision = None

    @property
    def parameters(self):
        return self._parameters

    @property
    def last_decision(self):
        return self._last_decision

    @property
    def coverage(self):
        """Detached lifetime counters by class; log alongside the frozen parameters.

        ``overrides`` counts actual reject-to-accept flips, not every visit to
        an AA grant branch. ``branches`` counts how every request was decided.
        """
        fields = ('received', 'accepted', 'proposed_rejects', 'overrides', 'rejected')
        return {name: {**{field: self._totals[i][field] for field in fields},
                       'branches': dict(self._branches[i])}
                for i, name in enumerate(('transactional', 'analytical'))}

    def decide(self, uid, analytical, proposed_reject, now) -> bool:
        """Return final accepted bool and record this arrival exactly once."""
        if type(analytical) is not bool or type(proposed_reject) is not bool:
            raise ValueError('analytical and proposed_reject must be bools')
        time = _fraction(now, 'now')
        if self._last_time is not None and time < self._last_time:
            raise ValueError('now must be nondecreasing')
        tick = time // self._step
        first = tick - self._n_ticks + 1
        while self._buckets and self._buckets[0][0] < first:
            _, received, accepted = self._buckets.popleft()
            for i in (0, 1):
                self._received[i] -= received[i]
                self._accepted[i] -= accepted[i]

        i = int(analytical)
        received, accepted = tuple(self._received), tuple(self._accepted)
        admit, reason, probability = self._evaluate(i, proposed_reject, received, accepted)
        draw = None
        if probability is not None:
            draw = self._rng.random()
            admit = draw < probability
            reason += '_accept' if admit else '_reject'
        override = proposed_reject and admit
        self._last_decision = BouncerDecision(
            now, analytical, proposed_reject, admit, override, reason, first, tick,
            received, accepted, None if probability is None else float(probability), draw,
        )

        if not self._buckets or self._buckets[-1][0] != tick:
            self._buckets.append((tick, [0, 0], [0, 0]))
        _, bucket_received, bucket_accepted = self._buckets[-1]
        bucket_received[i] += 1
        bucket_accepted[i] += admit
        self._received[i] += 1
        self._accepted[i] += admit
        totals = self._totals[i]
        totals.update(received=1, accepted=int(admit), rejected=int(not admit),
                      proposed_rejects=int(proposed_reject), overrides=int(override))
        self._branches[i][reason] += 1
        self._last_time = time
        return admit

    def _evaluate(self, i, reject, received, accepted):
        if self._parameters.mode == 'aa':
            # Algo. 2: empty history gets a pass even with allowance=0. The
            # cutoff is strict, and the random stage is for remaining rejects.
            if not received[i]:
                return True, 'aa_empty', None
            if Fraction(accepted[i], received[i]) < self._allowance:
                return True, 'aa_below_allowance', None
            if reject:
                return False, 'aa_random', self._allowance
        if not reject:
            return True, 'base_accept', None
        if self._parameters.mode == 'htu':
            # Algo. 3 has AAR/ARR typos and a bare “Accept” after rand().
            # The prose defines one unweighted average and a reject override.
            # Include absent classes as 0 via max(received, 1), exactly as the
            # pseudocode's fixed QT denominator; not an average over arrivals.
            ratios = tuple(Fraction(a, max(r, 1)) for a, r in zip(accepted, received))
            average = (ratios[0] + ratios[1]) / 2
            if ratios[i] < average:  # Implies average > 0, so no division by zero.
                x = (average - ratios[i]) / average
                return False, 'htu_random', self._alpha * x / (1 + x)
            return False, 'htu_not_underserved', None
        return False, 'base_reject', None


def _nonnegative(value, name):
    if type(value) not in (int, float) or not isfinite(value) or value < 0:
        raise ValueError(f'{name} must be finite and nonnegative')
    return value


@dataclass(frozen=True)
class ServiceStats:
    """Mean and exact nearest-rank p50/p90, in seconds."""

    mean: float
    p50: float
    p90: float

    def __post_init__(self):
        _nonnegative(self.mean, 'mean')
        _nonnegative(self.p50, 'p50')
        _nonnegative(self.p90, 'p90')
        if self.p50 > self.p90:
            raise ValueError('service p50 must be <= p90')

    @classmethod
    def from_samples(cls, samples):
        ordered = sorted(_nonnegative(value, 'service duration') for value in samples)
        if not ordered:
            raise ValueError('cannot summarize an empty service sample')
        return cls._from_valid_sorted(ordered)

    @classmethod
    def _from_valid_sorted(cls, ordered):
        n = len(ordered)
        return cls(mean(ordered), ordered[(n - 1) // 2], ordered[(9 * n - 1) // 10])


@dataclass(frozen=True)
class ServiceSnapshot:
    stats: ServiceStats
    samples: int
    source: str  # 'window' or 'fallback'


@dataclass(frozen=True)
class BouncerPrediction:
    wait: float
    p50: float   # predicted response time (wait + service)
    p90: float
    service_p50: float
    service_p90: float
    slo_p50: float
    slo_p90: float
    exceeds_p50: bool
    exceeds_p90: bool
    proposed_reject: bool
    queued: tuple[int, int]
    service: tuple[ServiceSnapshot, ServiceSnapshot]   # transactional, analytical
    read_window: int | None


@dataclass(frozen=True)
class BouncerAdmissionDecision(BouncerPrediction):
    accepted: bool
    override: bool
    fairness: BouncerDecision | None


class BouncerAdmission:
    """Serial Algorithm 1 with optional §4 wrapper and per-class cold fallback.

    Use one monotonic clock (seconds) for both observe and decide. Service
    windows are [origin + k*window_seconds, origin + (k+1)*window_seconds).
    Only the immediately preceding full window is read. Samples go to the
    current write window by completion time and never affect its predictions.
    Missing class samples (including after a lull) use the frozen independent
    per-class calibration supplied in fallback. This differs from Appendix A's
    preferred pooled/default-SLO fallback and stale-histogram retention.

    The proxy owns the FIFO and passes per-class waiting counts before enqueue;
    in-service and incoming requests do not count. Call observe only for a
    successful completion, with dequeue-to-response-ready duration. Validate
    requests and apply any independent capacity gate before decide. Pass times
    relative to the trial origin for consistent reproducible bucket boundaries.
    """

    def __init__(self, slots, *, window_seconds, fallback, fairness=None, origin=0.0):
        if type(slots) is not int or slots <= 0:
            raise ValueError('slots must be a positive integer')
        self._slots = slots
        self._window = _fraction(window_seconds, 'window_seconds')
        self._origin = _fraction(origin, 'origin')
        if self._window <= 0:
            raise ValueError('window_seconds must be positive')
        if set(fallback) != {False, True}:
            raise ValueError('fallback requires both query classes')
        if fairness is not None and not isinstance(fairness, BouncerFairness):
            raise ValueError('fairness must be a BouncerFairness or None')
        fallback_stats = tuple(fallback[k] for k in (False, True))
        self._fallback = tuple(ServiceSnapshot(
            value if isinstance(value, ServiceStats) else ServiceStats(*value),
            0, 'fallback') for value in fallback_stats)
        self._fairness = fairness
        self._tick = 0
        self._last_time = self._origin
        self._read = self._fallback
        self._write = ([], [])

    def _advance(self, now):
        time = _fraction(now, 'now')
        if time < self._last_time:
            raise ValueError('now must be nondecreasing and at or after origin')
        tick = (time - self._origin) // self._window
        if tick != self._tick:
            if tick == self._tick + 1:
                self._read = tuple(
                    ServiceSnapshot(ServiceStats._from_valid_sorted(sorted(samples)),
                                    len(samples), 'window') if samples else self._fallback[i]
                    for i, samples in enumerate(self._write))
            else:
                self._read = self._fallback
            self._write = ([], [])
            self._tick = tick
        self._last_time = time

    def observe(self, analytical, duration, now):
        """Record the completed request's service-only duration in seconds."""
        if type(analytical) is not bool:
            raise ValueError('analytical must be a bool')
        duration = _nonnegative(duration, 'service duration')
        self._advance(now)
        self._write[int(analytical)].append(duration)

    def predict(self, analytical, queued, targets, now) -> BouncerPrediction:
        """Advance service windows and compute Algorithm 1 without updating fairness."""
        if type(analytical) is not bool:
            raise ValueError('analytical must be a bool')
        if set(queued) != {False, True}:
            raise ValueError('queued requires both query classes')
        counts = tuple(queued[k] for k in (False, True))
        if any(type(n) is not int or n < 0 for n in counts):
            raise ValueError('queued counts must be nonnegative integers')
        slo_p50, slo_p90 = targets
        _nonnegative(slo_p50, 'p50 target')
        _nonnegative(slo_p90, 'p90 target')
        if slo_p50 > slo_p90:
            raise ValueError('p50 target must be <= p90 target')
        self._advance(now)
        wait = sum(n * s.stats.mean for n, s in zip(counts, self._read)) / self._slots
        stats = self._read[int(analytical)].stats
        p50, p90 = wait + stats.p50, wait + stats.p90
        exceeds_p50, exceeds_p90 = p50 > slo_p50, p90 > slo_p90
        return BouncerPrediction(wait, p50, p90, stats.p50, stats.p90, slo_p50, slo_p90,
                                 exceeds_p50, exceeds_p90, exceeds_p50 or exceeds_p90,
                                 counts, self._read, self._tick - 1 if self._tick else None)

    def decide(self, uid, analytical, queued, targets, now) -> BouncerAdmissionDecision:
        """Record one arrival and return its final admission decision and audit."""
        pred = self.predict(analytical, queued, targets, now)
        accepted = not pred.proposed_reject
        fairness_decision = None
        if self._fairness is not None:
            # Fairness uses the same trial-relative origin as the service windows.
            relative_now = now if self._origin == 0 else float(self._last_time - self._origin)
            accepted = self._fairness.decide(uid, analytical, pred.proposed_reject, relative_now)
            fairness_decision = self._fairness.last_decision
        return BouncerAdmissionDecision(**vars(pred), accepted=accepted,
                                        override=accepted and pred.proposed_reject,
                                        fairness=fairness_decision)


def _self_test():
    import json
    import unittest
    from dataclasses import FrozenInstanceError

    class Tests(unittest.TestCase):
        def test_aa_empty_even_at_zero_and_exact_tick_expiry(self):
            g = BouncerFairness('AA', 0, allowance=0, window_seconds=.3, step_seconds=.1)
            self.assertTrue(g.decide('u', False, True, 0))
            self.assertFalse(g.decide('u', False, True, .2))
            self.assertFalse(g.decide('u', False, True, .3))
            self.assertEqual(g.last_decision.history_received, (1, 0))
            self.assertEqual((g.last_decision.window_first_tick, g.last_decision.window_tick), (1, 3))
            self.assertTrue(g.decide('u', False, True, 20))
            self.assertEqual(g.last_decision.history_received, (0, 0))

        def test_aa_strict_cutoff_and_random_stages(self):
            g = BouncerFairness('aa', 1, allowance=.5)
            self.assertTrue(g.decide(None, True, True, 0))  # Empty; no draw.
            self.assertTrue(g.decide(None, True, True, 0))  # .134 < .5
            self.assertFalse(g.decide(None, True, True, 0))  # .847 >= .5
            self.assertFalse(g.decide(None, True, True, 0))  # .764 >= .5
            self.assertTrue(g.decide(None, True, True, 0))  # AR == .5; .255 < .5
            self.assertEqual(g.last_decision.reason, 'aa_random_accept')
            self.assertEqual(g.last_decision.history_accepted, (0, 2))
            h = BouncerFairness('aa', 0, allowance=.6)
            self.assertTrue(h.decide(None, False, False, 0))  # Pass is not an override.
            self.assertFalse(h.decide(None, False, True, 0))  # .844 >= .6
            self.assertTrue(h.decide(None, False, True, 0))  # AR=.5 < .6
            self.assertEqual(h.last_decision.reason, 'aa_below_allowance')
            self.assertIsNone(h.last_decision.random_draw)
            self.assertEqual(h.coverage['transactional']['overrides'], 1)

        def test_htu_equal_weight_absence_and_final_counts(self):
            g = BouncerFairness('HtU', 1, alpha=1)
            self.assertFalse(g.decide(0, True, True, 0))  # Both classes at 0.
            for _ in range(3):
                self.assertTrue(g.decide(0, False, False, 0))
            self.assertTrue(g.decide(1, True, True, 0))  # p=.5, draw=.134
            self.assertEqual(g.last_decision.probability, .5)
            self.assertFalse(g.decide(1, True, True, 0))  # AAR=.75, AR=.5, p=.25
            self.assertEqual(g.last_decision.probability, .25)
            self.assertEqual(g.last_decision.history_accepted, (3, 1))
            self.assertFalse(g.decide(1, False, True, 2))  # Fresh window; zero average.
            self.assertIsNone(g.last_decision.random_draw)
            h = BouncerFairness('htu', 0, alpha=.4)
            self.assertTrue(h.decide(0, False, False, 0))
            self.assertFalse(h.decide(0, True, True, 0))  # No prior analytical arrivals.
            self.assertEqual(h.last_decision.probability, .2)

        def test_base_and_audit_snapshot(self):
            g = BouncerFairness('base', 0)
            self.assertFalse(g.decide(0, False, True, 1))
            self.assertTrue(g.decide(0, False, False, 1))
            saved = g.coverage
            self.assertEqual(saved['transactional'], dict(received=2, accepted=1, rejected=1,
                                                          proposed_rejects=1, overrides=0,
                                                          branches={'base_reject': 1, 'base_accept': 1}))
            saved['transactional']['branches'].clear()
            self.assertEqual(len(g.coverage['transactional']['branches']), 2)

        def test_frozen_params_replay_and_opaque_uid(self):
            class Opaque:
                def __hash__(self):
                    raise AssertionError('uid must not be hashed')

                def __bool__(self):
                    raise AssertionError('uid must not be inspected')

            g = BouncerFairness('aa', 42, calibration_id='prior-benign-v1')
            with self.assertRaises(FrozenInstanceError):
                g.parameters.seed = 1
            h = BouncerFairness(**json.loads(json.dumps(asdict(g.parameters))))
            for k in range(100):
                args = (k % 2 == 1, k % 7 != 0, k / 100)
                self.assertEqual(g.decide(Opaque(), *args), h.decide(k, *args))
                self.assertEqual(g.last_decision, h.last_decision)
            self.assertEqual(g.coverage, h.coverage)

        def test_bad_inputs_leave_state_unchanged(self):
            for kwargs in ({'window_seconds': .355}, {'step_seconds': 0},
                           {'allowance': float('nan')}, {'alpha': 0}):
                with self.assertRaises(ValueError):
                    BouncerFairness('aa', 0, **kwargs)
            g = BouncerFairness('aa', 0)
            self.assertTrue(g.decide(0, True, True, 1))
            saved = g.coverage
            last = g.last_decision
            for analytical, reject, now in ((1, True, 2), (True, 1, 2),
                                            (True, True, .99), (True, True, float('inf'))):
                with self.assertRaises(ValueError):
                    g.decide(0, analytical, reject, now)
            self.assertEqual(saved, g.coverage)
            self.assertIs(last, g.last_decision)

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Tests)
    return unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful()


if __name__ == '__main__':
    raise SystemExit(0 if _self_test() else 1)
