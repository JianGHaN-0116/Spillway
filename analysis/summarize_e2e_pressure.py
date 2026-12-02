"""Independently reconcile all pressure-study runs and generate paper estimates."""
import argparse
import csv
from collections import Counter, defaultdict
import json
from hashlib import sha256
from math import isclose
from pathlib import Path
from statistics import mean, median

from e2e_admission_audit import audit

ORDER = ('control', 'e4_profile', 'e5_profile')
LABELS = {'fifo': 'FIFO', 'casa': 'CASA-inspired (8 virtual)', 'casa16': 'CASA-inspired (16 virtual)',
          'bouncer': 'Bouncer adaptation', 'spillway_core': r'\sys{} core'}


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def summarize(root):
    manifest = read(root / 'manifest.json')
    policies = manifest['policies']
    groups = read(root / 'groups.json')
    current_reference = sha256((root / 'calibration.json').read_bytes()).hexdigest()
    accepted = [g for g in groups if g['valid']]
    expected = {(scenario, seed) for scenario in ORDER for seed in manifest['seeds']}
    if len(accepted) != len(expected) or {(g['scenario'], g['seed']) for g in accepted} != expected:
        raise ValueError('not all paired groups have exactly one valid attempt')
    with (root / 'paired.csv').open(newline='', encoding='utf-8') as stream:
        csv_rows = list(csv.DictReader(stream))
    paired = {(r['scenario'], int(r['seed']), r['policy'], r['cohort'], r['cls']): r for r in csv_rows}
    if len(paired) != len(csv_rows):
        raise ValueError('duplicate CSV cell')
    checked_rows = 0
    collected = defaultdict(list)
    inspection = defaultdict(list)
    totals = Counter()
    for g in accepted:
        sc, seed = g['scenario'], g['seed']
        group = root / f'{sc}-{seed}'
        plan = read(group / 'plan.json')
        plan_hash = sha256((group / 'plan.json').read_bytes()).hexdigest()
        ordinary = [q for q in plan if q['cohort'] == 'ordinary']
        if ordinary != read(root / f'control-{seed}' / 'plan.json'):
            raise ValueError(f'ordinary request plan mismatch: {group}')
        if set(g['order']) != set(policies):
            raise ValueError(f'policy set mismatch: {group}')
        for policy in policies:
            directory = group / f"{g['attempt']}-{policy}"
            cfg = read(directory / 'config.json')
            if (cfg['plan_sha256'] != plan_hash or cfg['reference_sha256'] != current_reference
                    or cfg['slots'] != manifest['slots'] or cfg['policy'] != policy):
                raise ValueError(f'configuration mismatch: {directory}')
            client, proxy, saved = (read(directory / name) for name in ('client.json', 'proxy.json', 'audit.json'))
            a, x = client['requests'], proxy['requests']
            recheck = audit(plan, a, x)
            if client['errors'] or not recheck['valid'] or recheck['categories'] != saved['categories']:
                raise ValueError(f'raw log reconciliation failed: {directory}')
            totals.update(planned=len(plan), **recheck['categories']['all']['status_counts'])
            totals['send_deviations'] += recheck['schedule']['violations']
            virtual = manifest['policy_settings'].get(policy, {}).get('virtual_budget', manifest['slots'])
            if proxy['max_running'] > manifest['slots'] or proxy['max_weighted_slots'] > virtual:
                raise ValueError(f'slot budget exceeded: {directory}')
            if policy == 'bouncer':
                for row in x:
                    p = row['prediction']
                    w = (p['queued_point'] * p['mean_point'] + p['queued_aggregate'] * p['mean_aggregate']) / manifest['slots']
                    rejected = w + p['service_p50'] > p['slo_p50'] or w + p['service_p90'] > p['slo_p90']
                    if not isclose(w, p['wait']) or rejected != (row['status'] == 'rejected'):
                        raise ValueError(f'{row["id"]}: Bouncer gate arithmetic mismatch in {directory}')
            details = dict(seed=seed, gate_checks=proxy['gate_checks'], gate_triggers=proxy['gate_triggers'],
                           bands=proxy['band_counts'], max_db_concurrency=proxy['max_running'],
                           max_weighted_slots=proxy['max_weighted_slots'])
            if policy in ('casa', 'casa16'):
                weights = Counter(row['slot_weight'] for row in x if 'slot_weight' in row)
                if any(row['occupied_slots_after_pick'] > virtual for row in x if 'slot_weight' in row):
                    raise ValueError(f'CASA ledger exceeds slot budget: {directory}')
                details.update(weights=weights,
                               level_changes=sum(e['previous'] != e['next'] for e in proxy['policy_events']))
            inspection[policy, sc].append(details)
            for tag, cls in (('transactional', 'oltp'), ('analytical', 'olap')):
                for cohort in ('ordinary', 'shadow'):
                    req = [q for q in plan if q['cohort'] == cohort and q['analytical'] == (cls == 'olap')]
                    if not req:
                        continue
                    ids = {q['id'] for q in req}
                    cx, xx = [[r for r in rows if r['id'] in ids] for rows in (a, x)]
                    counts = audit(req, cx, xx)['categories'][tag]
                    paired_row = paired[sc, seed, policy, cohort, cls]
                    checked_rows += 1
                    if any(int(paired_row[k]) != counts[j] for k, j in [('planned', 'planned'), ('sent', 'sent'),
                                                                          ('verified', 'success'), ('within', 'within_target')]):
                        raise ValueError(f'CSV counts mismatch: {directory}')
                    value = 100 * counts['within_target'] / counts['planned']
                    elapsed = [r['dispatched'] - r['enqueued'] for r in xx if r['status'] == 'ok']
                    collected[policy, sc, cohort, cls].append(dict(
                        seed=seed, on_time_pct=value, planned=counts['planned'], sent=counts['sent'],
                        counts=counts['status_counts'], p99_seconds=counts['success_p99'],
                        median_success_queue_ms=1000 * median(elapsed) if elapsed else None))
    if checked_rows != len(paired):
        raise ValueError('unexpected CSV rows')
    policy_report = {p: {s: {'policy_states': inspection[p, s]} for s in ORDER} for p in policies}
    for (policy, sc, cohort, cls), rows in collected.items():
        rows.sort(key=lambda row: row['seed'])
        values = [r['on_time_pct'] for r in rows]
        policy_report[policy][sc].setdefault(cohort, {})[cls] = dict(
            mean=mean(values), minimum=min(values), maximum=max(values), runs=rows)
    return dict(accepted_groups=len(accepted), accepted_trials=len(accepted) * len(policies),
                retries=[g for g in groups if not g['valid']], totals=totals, policies=policy_report)


def latex(s):
    lines = [r'\begin{table}[!t]',
             r'\caption{Benign requests meeting their deadline under bounded E4/E5 archive-derived pressure (\% of planned, three-seed mean). The original attack requests are not replayed.}',
             r'\label{tab:pressure-e2e}', r'\centering\small', r'\begin{tabular}{lrrrrrr}', r'\toprule',
             r'& \multicolumn{2}{c}{No added load} & \multicolumn{2}{c}{E4 profile} & \multicolumn{2}{c}{E5 profile} \\',
             r'\cmidrule(lr){2-3}\cmidrule(lr){4-5}\cmidrule(lr){6-7}',
             r'Policy & OLTP & OLAP & OLTP & OLAP & OLTP & OLAP \\', r'\midrule']
    for p in s['policies']:
        label = LABELS[p]
        numbers = [f"{s['policies'][p][scenario]['ordinary'][cls]['mean']:.1f}"
                   for scenario in ORDER for cls in ('oltp', 'olap')]
        lines.append(' & '.join([label, *numbers]) + r' \\')
    return '\n'.join(lines + [r'\bottomrule', r'\end{tabular}', r'\end{table}']) + '\n'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('archive', type=Path)
    p.add_argument('--tex', type=Path)
    args = p.parse_args()
    result = summarize(args.archive)
    (args.archive / 'summary.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    if args.tex:
        args.tex.write_text(latex(result), encoding='utf-8')
    print(result['totals'])
    print(latex(result))


if __name__ == '__main__':
    main()
