"""Coarsen local attack archives into bounded, SQL-free benchmark fixtures.

Only eight time-bin counts are retained. The original request text, parameters,
identities, arrival timestamps and outcomes are not used as wire inputs.
"""
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
import json
import random

from benchmark_live_admission import DURATION, ROOT, ROWS, Query
from benchmark_e2e_admission import plans

SCENARIOS = {'e4_profile': ('E4_lowcost', False), 'e5_profile': ('E5_highcost', True)}
WINDOW = (30, 90)
BINS = 8
SHADOW_COUNT = 192
BIN_LIMIT = 36


def profile(scenario, seed):
    name, _ = SCENARIOS[scenario]
    files = sorted((ROOT / 'results' / 'raw').glob(f'{name}__proposed_s{seed}.c[0-2].jsonl'))
    if len(files) != 3:
        raise ValueError(f'{name} {seed}: expected 3 archive cohorts')
    cohort_data, sources, starts = [], [], []
    for file in files:
        raw = file.read_bytes()
        sources.append({'path': str(file.relative_to(ROOT)), 'sha256': sha256(raw).hexdigest()})
        lines = iter(raw.splitlines())
        starts.append(json.loads(next(lines))['meta']['start'])
        for line in lines:
            row = json.loads(line)
            if row['atk']:
                cohort_data.append(row['t_send'])
    lo, hi = WINDOW
    mask = [0] * BINS
    for timestamp in cohort_data:
        at = timestamp - min(starts)
        if lo <= at < hi:
            mask[int((at - lo) * BINS / (hi - lo))] += 1
    if not sum(mask):
        raise ValueError(f'{name} {seed}: empty archive profile')
    # Under capped proportional apportionment, never put all shadow requests in one bin.
    weights = [n / sum(mask) for n in mask]
    counts = [0] * BINS
    for _ in range(SHADOW_COUNT):
        candidates = [b for b in range(BINS) if counts[b] < BIN_LIMIT]
        chosen = min(candidates, key=lambda b: (-(weights[b] * SHADOW_COUNT - counts[b]), b))
        counts[chosen] += 1
    return dict(archive_counts=mask, fixture_counts=counts, window_seconds=WINDOW,
                max_per_bin=BIN_LIMIT, sources=sources)


def build(seed, costs):
    common = [dict(q, cohort='ordinary', identity=(400 + q['identity'] % 16 if q['analytical']
                                                     else q['identity'] % 360))
              for q in plans(seed, costs)['steady']]
    result = {'control': (common, None)}
    for scenario, (_, analytical) in SCENARIOS.items():
        distribution = profile(scenario, seed)
        rng = random.Random(17_000 + seed)
        extra = []
        width = DURATION / BINS
        for b, count in enumerate(distribution['fixture_counts']):
            for i in range(count):
                at = width * (b + (i + .5) / count)
                parameter = rng.randrange(30) if analytical else rng.randint(1, ROWS)
                # Fixed disjoint synthetic identities; no archived identities enter TCP.
                uid = (416 if analytical else 360) + len(extra) % (8 if analytical else 40)
                q = Query(at, analytical, parameter, uid)
                extra.append(dict(id=f'shadow-{len(extra):04d}', cohort='shadow', target=q.target, **asdict(q)))
        merged = sorted(common + extra, key=lambda q: q['at'])
        assert Counter(q['cohort'] for q in merged)['shadow'] == SHADOW_COUNT
        result[scenario] = merged, distribution
    return result
