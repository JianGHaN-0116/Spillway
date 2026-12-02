"""Summarize a completed TCP admission archive; emit a compact LaTeX table."""
import argparse
import csv
import hashlib
import json
import math
import statistics as stats
from collections import Counter
from pathlib import Path

from e2e_admission_audit import audit

LABELS = {'fifo': 'FIFO', 'cost_fair': 'Cost-fair', 'adaptive_slots': 'Adaptive slots',
          'bouncer': 'Bouncer adaptation', 'spillway_core': r'\sys{} core'}
SCENARIOS = ('steady', 'burst')
CLASSES = ('oltp', 'olap')


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def summarize(root):
    manifest = load(root / 'manifest.json')
    groups = load(root / 'groups.json')
    accepted = {(g['scenario'], g['seed']): g for g in groups if g['valid']}
    if set(accepted) != {(s, seed) for s in SCENARIOS for seed in manifest['seeds']}:
        raise ValueError('some scenario/seed groups are missing')
    if sum(g['valid'] for g in groups) != len(accepted):
        raise ValueError('multiple accepted attempts for a group')
    with (root / 'paired.csv').open(newline='', encoding='utf-8') as stream:
        csv_rows = list(csv.DictReader(stream))
    paired = {(r['scenario'], int(r['seed']), r['policy'], r['cls']): r for r in csv_rows}
    if len(paired) != len(csv_rows) or len(paired) != len(accepted) * len(LABELS) * len(CLASSES):
        raise ValueError('expected exactly one row per scenario/seed/policy/class')
    summary = {p: {s: {} for s in SCENARIOS} for p in LABELS}
    audit_counts = Counter()
    for (scenario, seed), group in accepted.items():
        folder = root / f'{scenario}-{seed}'
        plan = load(folder / 'plan.json')
        plan_hash = sha(folder / 'plan.json')
        plan_ids = {kind: {p['id'] for p in plan if p['analytical'] is kind} for kind in (False, True)}
        reference_hash = sha(root / 'reference.json')
        if set(group['order']) != set(LABELS):
            raise ValueError('group is missing policies')
        for policy in LABELS:
            run = folder / f"{group['attempt']}-{policy}"
            a, cfg = load(run / 'audit.json'), load(run / 'config.json')
            if (not a['valid'] or not a['reconciled'] or cfg['plan_sha256'] != plan_hash
                    or cfg['reference_sha256'] != reference_hash or cfg['slots'] != manifest['slots']):
                raise ValueError(f'invalid archive: {run}')
            client = load(run / 'client.json')
            proxy_info = load(run / 'proxy.json')
            proxy = proxy_info['requests']
            check = audit(plan, client['requests'], proxy, send_lag_limit=cfg['send_lag_limit'],
                          send_lag_fraction=cfg['send_lag_fraction'])
            if (client['errors'] or not check['valid'] or check['categories'] != a['categories']
                    or check['schedule'] != a['schedule'] or proxy_info['max_running'] > cfg['slots']):
                raise ValueError(f'raw logs fail independent reconciliation: {run}')
            audit_counts.update(planned=a['schedule']['planned'], deviations=a['schedule']['violations'],
                                **a['categories']['all']['status_counts'])
            for cls, key, analytical in [('oltp', 'transactional', False), ('olap', 'analytical', True)]:
                r = paired[scenario, seed, policy, cls]
                c = a['categories'][key]
                for column in ('planned', 'sent', 'success', 'within_target'):
                    if int(r[column]) != c[column]:
                        raise ValueError(f'audit/CSV mismatch for {column}: {run}')
                on_time = 100 * c['within_target'] / c['planned']
                if not math.isclose(on_time, float(r['on_time_pct']), abs_tol=1e-9):
                    raise ValueError(f'audit/CSV mismatch in on-time percentage: {run}')
                stage = Counter()
                admitted = [x for x in proxy if x['id'] in plan_ids[analytical] and x['status'] == 'ok']
                if admitted:
                    for name, left, right in [('admission', 'received', 'decided'),
                                              ('queue', 'enqueued', 'dispatched'),
                                              ('executor', 'dispatched', 'db_started'),
                                              ('libpq', 'db_started', 'db_returned'),
                                              ('response', 'db_returned', 'responded')]:
                        stage[name] = 1000 * stats.median(x[right] - x[left] for x in admitted)
                summary[policy][scenario].setdefault(cls, []).append(dict(
                    seed=seed, pct=on_time, planned=c['planned'], sent=c['sent'],
                    counts=c['status_counts'], p99_ms=1000 * c['success_p99'] if c['success_p99'] is not None else None,
                    schedule_pct=100 * c['within_target_from_schedule'] / c['planned'],
                    successful_proxy_stage_median_ms=stage))
    for scenarios in summary.values():
        for classes in scenarios.values():
            for cls, rows in classes.items():
                rows.sort(key=lambda r: r['seed'])
                values = [r['pct'] for r in rows]
                classes[cls] = dict(mean=stats.mean(values), minimum=min(values), maximum=max(values), runs=rows)
    return dict(audit_totals=audit_counts, accepted_groups=len(accepted),
                rejected_attempts=[g for g in groups if not g['valid']], policies=summary)


def latex(summary):
    lines = [r'\begin{table}[!t]', r'\caption{Benign TCP end-to-end on-time completion (\% of planned requests; mean over three seeds). Deadlines are 50\,ms for OLTP and 400\,ms for OLAP.}',
             r'\label{tab:e2e-admission}', r'\centering\small', r'\begin{tabular}{lrrrr}', r'\toprule',
             r'& \multicolumn{2}{c}{Steady} & \multicolumn{2}{c}{Burst} \\',
             r'\cmidrule(lr){2-3}\cmidrule(lr){4-5}', r'Policy & OLTP & OLAP & OLTP & OLAP \\', r'\midrule']
    for policy, label in LABELS.items():
        cells = [f"{summary['policies'][policy][s][c]['mean']:.1f}" for s in SCENARIOS for c in CLASSES]
        lines.append(' & '.join([label, *cells]) + r' \\')
    lines.extend([r'\bottomrule', r'\end{tabular}', r'\end{table}'])
    return '\n'.join(lines) + '\n'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('archive', type=Path)
    p.add_argument('--tex', type=Path)
    args = p.parse_args()
    result = summarize(args.archive)
    (args.archive / 'summary.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    if args.tex:
        args.tex.write_text(latex(result), encoding='utf-8')
    for policy, label in LABELS.items():
        print(label, *(f"{result['policies'][policy][s][c]['mean']:.1f}" for s in SCENARIOS for c in CLASSES))


if __name__ == '__main__':
    main()
