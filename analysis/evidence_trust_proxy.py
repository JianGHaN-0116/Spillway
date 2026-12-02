"""Test-only state injection for the loopback, read-only benchmark proxy."""
import argparse
import asyncio
import time
from pathlib import Path

import e2e_admission_proxy as transport
from evidence_mechanism_proxy import EvidenceCore, EvidenceTrial
from dbdefense import config
from dbdefense.behavior import UserWindow
from dbdefense.controller import TokenBucket

CELLS = {'on_on': 'full', 'on_off': 'no_gates', 'off_on': 'no_discount', 'off_off': 'no_discount'}


class FixtureBucket(TokenBucket):
    def __init__(self, rate, empty):
        super().__init__(rate, max(1., 2 * rate))
        self.empty = empty
        self.first = True

    def take(self, n=1.):
        if self.first:
            # The first evaluation sees the selected token stock, without a startup refill.
            self.first = False
            if self.empty:
                self.tokens = 0.
                self.last = time.time()
                return False
        return super().take(n)


class FixtureCore(EvidenceCore):
    def __init__(self, ref, slots, cell):
        super().__init__(ref, slots, CELLS[cell])
        self.gates = cell.endswith('_on')
        self.nominal_discount = ref['online']['spillway']['discount']
        self.fixture = ref['trust_fixture']

    def decide(self, job, start, checks, triggers):
        uid = job.query.identity
        if uid not in self.users:
            trust, empty = self.fixture[str(uid)]
            user = self.users[uid] = UserWindow(start + job.query.at)
            user.trust = trust
            rate = config.IDQPS_MIN + (config.IDQPS_MAX - config.IDQPS_MIN) * trust ** 2
            self.buckets[uid] = FixtureBucket(rate, empty)
            job.log['initialized'] = True
        else:
            job.log['initialized'] = False
        job.log['initial_state'] = self.fixture[str(uid)]
        evaluate = self.engine.evaluate
        active = self.engine.trust_discount

        def capture(*args, **kwargs):
            result = evaluate(*args, **kwargs)
            try:
                self.engine.trust_discount = 0. if active else self.nominal_discount
                alternate = evaluate(*args, **kwargs)
            finally:
                self.engine.trust_discount = active
            def band(value):
                return 'H' if value < self.theta_low else 'M' if value < self.theta_high else 'L'
            job.log.update(fixed_alt_risk=alternate['risk'], fixed_alt_band=band(alternate['risk']))
            return result

        counts = checks.copy()
        self.engine.evaluate = capture
        try:
            result = super().decide(job, start, checks, triggers)
        finally:
            self.engine.evaluate = evaluate
        job.log['gate_evaluations'] = dict(checks - counts)
        return result


class FixtureTrial(EvidenceTrial):
    def __init__(self, db, ref, policy, slots, wait, timeout_ms, smoke=False):
        super().__init__(db, ref, 'fifo', slots, wait, timeout_ms, smoke)
        self.core = FixtureCore(ref, slots, policy)
        self.scheduler = self.core.scheduler


async def serve(args):
    original = transport.Trial
    transport.Trial = FixtureTrial
    try:
        await transport.serve(args)
    finally:
        transport.Trial = original


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--libpq', type=Path, required=True)
    parser.add_argument('--pg-port', type=int, choices=(55439,), required=True)
    parser.add_argument('--reference', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--policy', choices=CELLS, required=True)
    parser.add_argument('--slots', type=int, choices=(8,), required=True)
    parser.add_argument('--wait', type=float, choices=(.5,), required=True)
    parser.add_argument('--statement-ms', type=int, choices=(1500,), required=True)
    parser.set_defaults(smoke=False)
    asyncio.run(serve(parser.parse_args()))
