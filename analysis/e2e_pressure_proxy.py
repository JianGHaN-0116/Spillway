"""Shared loopback TCP/PG transport with pressure-study policy adapters."""
import asyncio
import json
import math
import statistics
from collections import deque
from pathlib import Path
from argparse import ArgumentParser

import e2e_admission_proxy as shared

REBALANCE = .1
BOUNCER_WINDOW = .5
CASA_INFLATE = 1.50
CASA_RELAX = 1.10
POLICY_SETTINGS = {
    'casa': {'label': 'CASA-inspired weighted slots', 'fifo': 'strict',
             'base_slot_cost': {'point': 1, 'aggregate': 2},
             'feedback': 'last-window libpq time versus isolated class median (max of class ratios)',
             'feedback_window_seconds': REBALANCE, 'increase_threshold': CASA_INFLATE,
             'decrease_threshold': CASA_RELAX, 'overweight_steps': [0, 1, 2]},
    'bouncer': {'label': 'Bouncer adaptation (Algorithm 1)', 'fifo': True,
                'sample_window_seconds': BOUNCER_WINDOW, 'slo_ms': {'point': [25, 50], 'aggregate': [200, 400]},
                'estimate': 'queue_count_times_class_mean / slots + class_quantile',
                'timing': 'dispatch to complete wire frame ready; isolated calibration fallback',
                'extensions': 'no optional starvation-control extensions'},
}
POLICY_SETTINGS['casa16'] = dict(POLICY_SETTINGS['casa'], virtual_budget=16)
POLICY_SETTINGS['casa']['virtual_budget'] = 8


def nearest(xs, fraction):
    return xs[math.ceil(fraction * len(xs)) - 1]


def bouncer_check(backlog, summaries, slots, cls, target):
    mean_wait = sum(backlog[k] * summaries[k][0] for k in (False, True)) / slots
    _, p50, p90 = summaries[cls]
    return mean_wait, p50, p90, (mean_wait + p50 > target / 2 or mean_wait + p90 > target)


def next_casa_level(level, window, medians):
    ratios = [statistics.median(times) / medians[k] for k, times in window.items() if times]
    if ratios:
        pressure = max(ratios)
        if pressure > CASA_INFLATE:
            return min(2, level + 1)
        if pressure < CASA_RELAX:
            return max(0, level - 1)
    return level


class PressureTrial(shared.Trial):
    def __init__(self, db, ref, policy, slots, wait, timeout_ms, smoke=False):
        super().__init__(db, ref, policy, slots, wait, timeout_ms, smoke)
        self.virtual_budget = POLICY_SETTINGS.get(policy, {}).get('virtual_budget', slots)
        self.weight_level = 0
        self.feedback_at = None
        self.completions = {False: [], True: []}
        self.service_times = {False: deque(), True: deque()}
        self.summaries = {k: self.summary(self.calibration[k]) for k in (False, True)}
        self.history_update = None
        self.max_weight = 0
        self.policy_events = []

    def submit(self, msg, writer):
        if len(self.seen) >= (6 if self.smoke else 2600):
            raise ValueError('fixed benchmark request budget exceeded')
        super().submit(msg, writer)

    @staticmethod
    def summary(samples):
        xs = sorted(samples)
        return statistics.mean(xs), nearest(xs, .5), nearest(xs, .9)

    def gate(self, job):
        if self.policy != 'bouncer':
            return super().gate(job)
        now = shared.CLOCK()
        if self.history_update is None:
            self.history_update = now + BOUNCER_WINDOW
        elif now >= self.history_update:
            for k, ds in self.service_times.items():
                while ds and ds[0][0] < now - BOUNCER_WINDOW:
                    ds.popleft()
                if ds:
                    self.summaries[k] = self.summary([t for _, t in ds])
            self.policy_events.append(dict(at=now, estimator_samples={str(k): len(ds) for k, ds in
                                                                       self.service_times.items()},
                                           summary=self.summaries.copy()))
            self.history_update = now + BOUNCER_WINDOW
        queued = {k: sum(p.query.analytical is k for p in self.pending) for k in (False, True)}
        q = job.query
        wait, p50, p90, rejected = bouncer_check(queued, self.summaries, self.slots, q.analytical, q.target)
        job.log['prediction'] = dict(index=self.gate_checks['predicted_slo'], wait=wait,
                                     queued_point=queued[False], queued_aggregate=queued[True],
                                     mean_point=self.summaries[False][0], mean_aggregate=self.summaries[True][0],
                                     service_p50=p50, service_p90=p90, slo_p50=q.target / 2, slo_p90=q.target,
                                     exceeds_p50=wait + p50 > q.target / 2, exceeds_p90=wait + p90 > q.target)
        self.gate_checks['predicted_slo'] += 1
        if rejected:
            self.gate_triggers['predicted_slo'] += 1
            return 'predicted_slo'
        return None

    def respond(self, writer, job, status, rows=None, error=None):
        if self.policy == 'bouncer' and status == 'ok':
            # Build the actual frame once and record when the response is ready.
            log = job.log
            msg = {'id': log['id'], 'status': status, 'rows': rows}
            payload = shared.wire(msg)
            ready = shared.CLOCK()
            self.service_times[job.query.analytical].append((ready, ready - log['dispatched']))
            log['response_queued'] = ready
            writer.write(payload)
            log.update(responded=shared.CLOCK(), response_bytes=len(payload), status=status)
            return
        if self.policy in ('casa', 'casa16') and status == 'ok':
            self.completions[job.query.analytical].append(job.log['db_returned'] - job.log['db_started'])
        super().respond(writer, job, status, rows, error)

    def pick(self, now):
        if self.policy not in ('casa', 'casa16'):
            return super().pick(now)
        if self.feedback_at is None:
            self.feedback_at = now + REBALANCE
        elif now >= self.feedback_at:
            count = {str(k): len(v) for k, v in self.completions.items()}
            next_level = next_casa_level(self.weight_level, self.completions, self.cost)
            self.policy_events.append(dict(at=now, previous=self.weight_level,
                                           next=next_level, samples=count))
            self.weight_level = next_level
            self.completions = {False: [], True: []}
            self.feedback_at = now + REBALANCE
        if not self.pending:
            return None
        job = self.pending[0]
        weight = 2 + self.weight_level if job.query.analytical else 1
        used = sum(j.log['slot_weight'] for j in self.running.values())
        if used + weight > self.virtual_budget:
            return None
        self.max_weight = max(self.max_weight, used + weight)
        job.log.update(slot_weight=weight, occupied_slots_after_pick=used + weight)
        return job


async def serve(args):
    # Reuse the identical transport and DB settings without changing the benign archive's source.
    shared.Trial = PressureTrial
    run = None
    original_init = PressureTrial.__init__

    def capture(self, *pargs, **kwargs):
        nonlocal run
        original_init(self, *pargs, **kwargs)
        run = self

    PressureTrial.__init__ = capture
    try:
        await shared.serve(args)
    finally:
        PressureTrial.__init__ = original_init
        if run and args.output.is_file():
            result = json.loads(args.output.read_text(encoding='utf-8'))
            result.update(policy_events=run.policy_events, max_weighted_slots=run.max_weight)
            args.output.write_text(json.dumps(result), encoding='utf-8')


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument('--libpq', required=True, type=Path)
    p.add_argument('--pg-port', required=True, type=int, choices=(55439,))
    p.add_argument('--reference', required=True, type=Path)
    p.add_argument('--output', required=True, type=Path)
    p.add_argument('--policy', choices=('fifo', 'casa', 'casa16', 'bouncer', 'spillway_core'), required=True)
    p.add_argument('--slots', type=int, choices=(8,), required=True)
    p.add_argument('--wait', type=float, choices=(.04, .5), required=True)
    p.add_argument('--statement-ms', type=int, choices=(100, 1500), required=True)
    p.add_argument('--smoke', action='store_true')
    asyncio.run(serve(p.parse_args()))


if __name__ == '__main__':
    main()
