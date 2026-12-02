"""Paired read-only TCP fixture for trust discount and hard admission gates."""
import argparse
import csv
import json
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from statistics import median

from benchmark_e2e_admission import ROOT, digest, dump, load
from e2e_admission_audit import audit
from evidence_trust_proxy import CELLS

HERE = Path(__file__).resolve().parent
SEEDS = (100, 200, 300)


def trial(args, out, plan_path, ref, cell):
    out.mkdir()
    status = out/'startup.json'
    dump(out/'config.json', dict(plan_sha256=digest(plan_path), reference_sha256=digest(ref),
                                cell=cell, slots=8, queue_seconds=.5, statement_ms=1500))
    with status.open('wb') as stdout, (out/'stderr').open('wb') as stderr:
        proc = subprocess.Popen([sys.executable, '-B', str(HERE/'evidence_trust_proxy.py'), '--policy', cell,
                                 '--libpq', str(args.libpq.resolve()), '--pg-port', '55439', '--slots', '8',
                                 '--wait', '.5', '--statement-ms', '1500', '--reference', str(ref),
                                 '--output', str(out/'proxy.json')], stdout=stdout, stderr=stderr)
        try:
            end = time.monotonic() + 90
            while b'\n' not in (line := status.read_bytes()):
                if proc.poll() is not None or time.monotonic() > end:
                    raise RuntimeError(f'proxy failed: {out}')
                time.sleep(.02)
            port = json.loads(line)['port']
            subprocess.run([sys.executable, '-B', str(HERE/'benchmark_e2e_admission.py'), '--client-port', str(port),
                            '--client-output', str(out/'client.json'), '--client-plan', str(plan_path)],
                           check=True, timeout=30)
            if proc.wait(timeout=15):
                raise RuntimeError(f'proxy failed: {out}')
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    plan, client, proxy = [load(p) for p in (plan_path, out/'client.json', out/'proxy.json')]
    records = proxy['requests']
    report = audit(plan, client['requests'], records)
    if client['errors'] or proxy['max_running'] > 8 or not report['valid']:
        dump(out/'audit.json', report)
        raise RuntimeError(f'invalid trial: {out}')
    coverage = Counter()
    for r in records:
        if r['initialized'] and r['gate_evaluations'].get('identity_bucket'):
            denied = (r['gate'] or r['shadow_rejection']) == 'identity_bucket'
            empty = r['initial_state'][1]
            assert empty == denied
            coverage['empty_seen' if empty else 'stocked_seen'] += 1
    assert coverage['empty_seen'] and coverage['stocked_seen'], (cell, coverage)
    report['coverage'] = coverage
    report['gate_checks'] = proxy['gate_checks']
    report['gate_triggers'] = proxy['gate_triggers']
    dump(out/'audit.json', report)
    return report, records


def metrics(seed, cell, plan, report, rows):
    for analytical, label, cat in ((False, 'OLTP', 'transactional'), (True, 'OLAP', 'analytical')):
        ids = {q['id'] for q in plan if q['analytical'] is analytical}
        selected = [r for r in rows if r['id'] in ids]
        waits = [1000*((r['dispatched'] if r['dispatched'] is not None else r['response_queued'])-r['enqueued'])
                 for r in selected if r['enqueued'] is not None]
        checks = Counter()
        bands = Counter(r['band'] for r in selected)
        for r in selected:
            checks.update(r['gate_evaluations'])
        c = report['categories'][cat]
        yield dict(seed=seed, cell=cell, cls=label, planned=c['planned'],
                   timely_pct=100*c['by_plan']['within_target'], final_pct=100*c['by_plan']['success'],
                   queue_median_ms=median(waits) if waits else None,
                   band_H=bands['H'], band_M=bands['M'], band_L=bands['L'],
                   fixed_band_change=sum(r['band'] != r['fixed_alt_band'] for r in selected),
                   gate_checks=checks['identity_bucket'], feedback_checks=checks['low_feedback'],
                   actual_identity_denial=sum(r['gate']=='identity_bucket' for r in selected),
                   shadow_identity_denial=sum(r['shadow_rejection']=='identity_bucket' for r in selected),
                   actual_feedback_denial=sum(r['gate']=='low_feedback' for r in selected),
                   shadow_feedback_denial=sum(r['shadow_rejection']=='low_feedback' for r in selected),
                   queue_depth_denial=sum((r['gate'] or '').startswith('queue_depth') for r in selected))


def csv_write(path, rows):
    with path.open('w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--libpq', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--single', action='store_true', help='use only the disjoint fixture seed 41')
    args = p.parse_args()
    source = ROOT/'results/evidence_mechanisms_20261125_retry'
    out = args.out.resolve()
    out.mkdir(parents=True)
    seeds = (41,) if args.single else SEEDS
    dump(out/'manifest.json', dict(seeds=seeds, cells=CELLS, source_sha256={
        str(f.relative_to(ROOT)):digest(f) for f in [*HERE.glob('evidence_trust_proxy.py'), Path(__file__).resolve(),
                                                    HERE/'evidence_mechanism_proxy.py', HERE/'e2e_admission_proxy.py']},
        fixture='trust .10/.90 by identity pair; full/empty alternate; zero elapsed refill on first take for empty',
        plans_origin=str(source.relative_to(ROOT))))
    rows = []
    for j, seed in enumerate(seeds):
        group = out/str(seed)
        group.mkdir()
        base = source/'heldout'/f'burst-{seed}'
        if args.single:
            base = source/'heldout'/'burst-100'
        plan = load(base/'plan.json')
        if args.single:
            plan = load(source/'online_calibration'/'spillway'/'41'/'plan.json')
        ref = load(base/'reference.json')
        ref['trust_fixture'] = {str(q['identity']): [.10 if q['identity'] % 4 < 2 else .90,
                                                      q['identity'] % 2 == 0] for q in plan}
        plan_path, ref_path = group/'plan.json', group/'reference.json'
        dump(plan_path, plan)
        dump(ref_path, ref)
        names = tuple(CELLS)
        order = names[j:]+names[:j]
        dump(group/'order.json', order)
        for cell in order:
            r, x = trial(args, group/cell, plan_path, ref_path, cell)
            rows.extend(metrics(seed, cell, plan, r, x))
            print(seed, cell, dict(r['coverage']), flush=True)
    csv_write(out/'cells.csv', rows)
    lookup = {(r['seed'],r['cls'],r['cell']):r for r in rows}
    effects = []
    for seed in seeds:
        for cls in ('OLTP','OLAP'):
            a,b,c,d = [lookup[seed,cls,key] for key in CELLS]
            for name, signed in [('discount_gate_on', [(a,1),(c,-1)]), ('discount_gate_off', [(b,1),(d,-1)]),
                                 ('gate_discount_on', [(a,1),(b,-1)]), ('gate_discount_off', [(c,1),(d,-1)]),
                                 ('interaction', [(a,1),(b,-1),(c,-1),(d,1)])]:
                effects.append(dict(seed=seed, cls=cls, effect=name, **{k:sum(row[k]*w for row,w in signed)
                                    for k in ('timely_pct','final_pct','queue_median_ms')}))
    csv_write(out/'paired_effects.csv', effects)


if __name__ == '__main__':
    main()
