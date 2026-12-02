"""Controlled TCP mechanism ablation, preserving risk-band routing across gate toggles."""
import argparse
import asyncio
from dataclasses import asdict
from pathlib import Path

from benchmark_live_admission import CoreAdmission, Query, Scheduler
from dbdefense import config
from dbdefense.scheduler import Item
from dbdefense.behavior import UserWindow
from dbdefense.controller import TokenBucket
from dbdefense.features import behavior_vector
import e2e_admission_proxy as wire
from e2e_pressure_proxy import PressureTrial, bouncer_check, BOUNCER_WINDOW

CORE = {
    'full': (True, True, True),
    'no_gates': (False, True, True),
    'no_isolation': (True, False, True),
    'neither': (False, False, True),
    'no_discount': (True, True, False),
}
BASELINES = ('fifo', 'bouncer', 'bouncer_aa', 'bouncer_htu')


class EvidenceCore(CoreAdmission):
    def __init__(self, reference, slots, policy):
        self.gates, isolation, discount = CORE[policy]
        _, scores = wire.decode_reference(reference)
        engine = self.fit([Query(**row) for row in reference['fit_trace']], scores)
        setting = reference['online']['spillway']
        engine.trust_discount = setting['discount'] if discount else 0.
        self.theta_low, self.theta_high = setting['bands']
        scheduler = Scheduler(C=slots, fast_share=setting.get('fast_share'))
        scheduler.cost_isolation = isolation
        super().__init__(engine, scores, scheduler)

    def decide(self, job, start, checks, triggers):
        q = job.query
        ts = start + q.at
        cost = self.scores[q.analytical, q.parameter if q.analytical else 1]
        user = self.users.setdefault(q.identity, UserWindow(ts))
        user.push(ts, str(q.analytical), cost, ('sales',), False, True)
        features = user.features(ts)
        features['trust'] = user.trust
        vector = behavior_vector(features, self.engine.norm)
        if q.identity not in self.cached:
            cached = self.cold_scores.get(tuple(vector))
            self.cached[q.identity] = self.engine.anomaly(features, None) if cached is None else cached
        self.pending[q.identity] = vector
        result = self.engine.evaluate(None, cost, features, self.snapshot(), anomaly=self.cached[q.identity])
        risk = result['risk']
        band = 'H' if risk < self.theta_low else 'M' if risk < self.theta_high else 'L'
        self.arrivals += 1
        self.bands[band] += 1
        self.low += band == 'L'
        job.log.update(band=band, risk=risk, trust_before=user.trust, shadow_rejection=None)
        denial = None
        if band != 'H':
            rate = config.IDQPS_MIN + (config.IDQPS_MAX - config.IDQPS_MIN) * user.trust ** 2
            bucket = self.buckets.get(q.identity)
            if bucket is None:
                self.buckets[q.identity] = bucket = TokenBucket(rate, max(1, 2 * rate))
            else:
                bucket.set_rate(rate)
            checks['identity_bucket'] += 1
            if not bucket.take():
                denial = 'identity_bucket'
            elif band == 'L' and user.trust < config.TRUST_GATE:
                checks['low_feedback'] += 1
                if not self.feedback.admit_low():
                    denial = 'low_feedback'
        user.trust = self.engine.trust_update(user.trust, result['behavior_raw'])
        if denial:
            triggers[denial if self.gates else 'shadow_' + denial] += 1
            if self.gates:
                return denial
            job.log['shadow_rejection'] = denial
        checks['queue_depth'] += 1
        item = Item(cost_score=result['cost_score'])
        if self.scheduler.enqueue_sync(item, band) != 'admit':
            triggers['queue_depth'] += 1
            return 'queue_depth_' + band
        job.item = item
        return None


class EvidenceTrial(PressureTrial):
    def __init__(self, db, ref, policy, slots, wait, timeout_ms, smoke=False):
        self.variant = policy
        parent = 'bouncer' if policy.startswith('bouncer') else 'fifo'
        super().__init__(db, ref, parent, slots, wait, timeout_ms, smoke)
        self.online = ref['online']
        self.fairness = None
        self.bouncer_admission = None
        if policy in CORE:
            self.core = EvidenceCore(ref, slots, policy)
            self.scheduler = self.core.scheduler
        elif policy in ('bouncer_aa', 'bouncer_htu'):
            from evidence_bouncer import BouncerFairness
            self.fairness = BouncerFairness(policy.split('_')[1], self.online['seed'],
                                           **self.online['bouncer']['fairness_' + policy.split('_')[1]])

        if parent == 'bouncer' and self.online['bouncer'].get('fixed_windows'):
            from evidence_bouncer import BouncerAdmission
            self.bouncer_admission = BouncerAdmission(
                slots, window_seconds=self.online['bouncer']['service_window'],
                fallback=self.summaries, fairness=self.fairness)

    def gate(self, job):
        if self.core:
            denial = self.core.decide(job, self.initial, self.gate_checks, self.gate_triggers)
            self.band_counts[job.log['band']] += 1
            if job.item is not None:
                self.jobs_by_item[job.item] = job
            return denial
        if self.policy != 'bouncer':
            return None
        if self.bouncer_admission is not None:
            q = job.query
            queued = {k: sum(p.query.analytical is k for p in self.pending) for k in (False, True)}
            decision = self.bouncer_admission.decide(q.identity, q.analytical, queued,
                                                      (q.target / 2, q.target), wire.CLOCK() - self.initial)
            job.log['prediction'] = asdict(decision)
            self.gate_checks['predicted_slo'] += 1
            self.gate_triggers['predicted_slo_candidate'] += decision.proposed_reject
            self.gate_triggers['fairness_override'] += decision.override
            self.gate_triggers['predicted_slo'] += not decision.accepted
            return None if decision.accepted else 'predicted_slo'
        window = self.online['bouncer']['service_window']
        now = wire.CLOCK()
        if self.history_update is None:
            self.history_update = now + window
        elif now >= self.history_update:
            for cls, ds in self.service_times.items():
                while ds and ds[0][0] < now - window:
                    ds.popleft()
                if ds:
                    self.summaries[cls] = self.summary([x for _, x in ds])
            self.history_update = now + window
        queued = {k: sum(p.query.analytical is k for p in self.pending) for k in (False, True)}
        q = job.query
        waiting, p50, p90, rejected = bouncer_check(queued, self.summaries, self.slots, q.analytical, q.target)
        self.gate_checks['predicted_slo'] += 1
        accepted = not rejected if self.fairness is None else self.fairness.decide(
            q.identity, q.analytical, rejected, now - self.initial)
        job.log['prediction'] = dict(wait=waiting, p50=p50, p90=p90, proposed_reject=rejected,
                                     override=accepted and rejected)
        if self.fairness is not None:
            job.log['fairness'] = asdict(self.fairness.last_decision)
        if rejected:
            self.gate_triggers['predicted_slo_candidate'] += 1
        if accepted and rejected:
            self.gate_triggers['fairness_override'] += 1
        if not accepted:
            self.gate_triggers['predicted_slo'] += 1
            return 'predicted_slo'
        return None

    def respond(self, writer, job, status, rows=None, error=None):
        if self.bouncer_admission is not None and status == 'ok':
            log = job.log
            payload = wire.wire({'id': log['id'], 'status': status, 'rows': rows})
            ready = wire.CLOCK()
            self.bouncer_admission.observe(job.query.analytical, ready - log['dispatched'], ready - self.initial)
            log['response_queued'] = ready
            writer.write(payload)
            log.update(responded=wire.CLOCK(), response_bytes=len(payload), status=status)
            return
        if job.item is not None:
            job.log['isolation_class'] = job.item.cls
        super().respond(writer, job, status, rows, error)


async def serve(args):
    original = wire.Trial
    wire.Trial = EvidenceTrial
    try:
        await wire.serve(args)
    finally:
        wire.Trial = original


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--libpq', required=True, type=Path)
    p.add_argument('--pg-port', required=True, type=int, choices=(55439,))
    p.add_argument('--reference', required=True, type=Path)
    p.add_argument('--output', required=True, type=Path)
    p.add_argument('--policy', required=True, choices=(*CORE, *BASELINES))
    p.add_argument('--slots', required=True, type=int, choices=(8,))
    p.add_argument('--wait', required=True, type=float, choices=(.04, .5))
    p.add_argument('--statement-ms', required=True, type=int, choices=(100, 1500))
    p.add_argument('--smoke', action='store_true')
    asyncio.run(serve(p.parse_args()))


if __name__ == '__main__':
    main()
