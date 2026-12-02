"""Evaluate local admission policies with bounded archive-derived pressure fixtures."""
import csv
import os
from pathlib import Path
import platform
import subprocess
import sys
import time
from argparse import ArgumentParser
from collections import Counter

from benchmark_e2e_admission import (CLIENT_TIMEOUT, ROOT, SEND_LAG_FRACTION, SEND_LAG_LIMIT,
                                      STATEMENT_MS, WAIT, calibration, client, digest, dump, load)
from benchmark_live_admission import DURATION, SEEDS
from e2e_admission_audit import audit
from e2e_pressure_plan import BIN_LIMIT, BINS, SHADOW_COUNT, build

HERE = Path(__file__).resolve().parent
POLICIES = ('fifo', 'casa', 'bouncer', 'spillway_core')
SLOTS = 8
PORT = 55439


def run_trial(args, out, plan_path, ref, policy, smoke=False):
    out.mkdir()
    wait, statement = (.04, 100) if smoke else (WAIT, STATEMENT_MS)
    config = dict(policy=policy, slots=SLOTS, db_host='127.0.0.1', db_port=PORT,
                  queue_seconds=wait, statement_ms=statement, client_seconds=CLIENT_TIMEOUT,
                  send_lag_seconds=SEND_LAG_LIMIT, send_lag_fraction=SEND_LAG_FRACTION,
                  plan_sha256=digest(plan_path), reference_sha256=digest(ref), smoke=smoke,
                  client_connections=1, protocol='TCP JSONL')
    dump(out / 'config.json', config)
    raw_proxy = out / 'proxy.json'
    command = [sys.executable, '-B', str(HERE / 'e2e_pressure_proxy.py'), '--policy', policy,
               '--libpq', str(args.libpq), '--pg-port', str(PORT), '--reference', str(ref),
               '--output', str(raw_proxy), '--slots', str(SLOTS), '--wait', str(wait),
               '--statement-ms', str(statement)]
    if smoke:
        command.append('--smoke')
    with (out / 'proxy.stdout').open('w+') as status, (out / 'proxy.stderr').open('w') as err:
        proc = subprocess.Popen(command, stdout=status, stderr=err)
        try:
            until = time.monotonic() + 90
            while True:
                ready = (out / 'proxy.stdout').read_text(encoding='utf-8').strip()
                if ready:
                    import json
                    port = json.loads(ready)['port']
                    break
                if proc.poll() is not None or time.monotonic() > until:
                    raise RuntimeError(f'proxy failed to start: {out}')
                time.sleep(.02)
            with (out / 'client.stderr').open('w') as cerr:
                subprocess.run([sys.executable, '-B', str(HERE / 'benchmark_e2e_admission.py'),
                                '--client-plan', str(plan_path), '--client-output', str(out / 'client.json'),
                                '--client-port', str(port)], check=True, timeout=30, stderr=cerr)
            if proc.wait(timeout=10):
                raise RuntimeError(f'proxy failed to finish: {out}')
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    plan = load(plan_path)
    client_log, proxy_log = load(out / 'client.json'), load(raw_proxy)
    a, b = client_log['requests'], proxy_log['requests']
    report = audit(plan, a, b, send_lag_limit=SEND_LAG_LIMIT, send_lag_fraction=SEND_LAG_FRACTION)
    report['proxy'].update({k: v for k, v in proxy_log.items() if k != 'requests'})
    if client_log['errors']:
        report['errors'] += client_log['errors']
        report['valid'] = False
    if smoke:
        if {r['id']: r['status'] for r in a} != {r['id']: r['expected'] for r in plan}:
            report['errors'].append('smoke status mismatch')
            report['valid'] = False
    else:
        categories = {}
        for cohort in ('ordinary', 'shadow'):
            selection = [q for q in plan if q['cohort'] == cohort]
            if not selection:
                continue
            ids = {q['id'] for q in selection}
            c, p = ([x for x in rows if x['id'] in ids] for rows in (a, b))
            sub = audit(selection, c, p)
            categories[cohort] = dict(metrics=sub['categories'], proxy=sub['proxy'])
        report['cohorts'] = categories
    dump(out / 'audit.json', report)
    return report


def paired_csv(out, runs):
    records = []
    for scenario, seed, policy, report in runs:
        for cohort, result in report['cohorts'].items():
            for cls, m in result['metrics'].items():
                if not m['planned'] or cls == 'all':
                    continue
                records.append(dict(scenario=scenario, seed=seed, policy=policy, cohort=cohort,
                                    cls='olap' if cls == 'analytical' else 'oltp', planned=m['planned'],
                                    sent=m['sent'], verified=m['success'], within=m['within_target'],
                                    on_time_pct=100 * m['within_target'] / m['planned'],
                                    verified_per_sent_pct=100 * m['success'] / m['sent'] if m['sent'] else None,
                                    p99_ms=None if m['success_p99'] is None else 1000 * m['success_p99'],
                                    **{k: v for k, v in m['status_counts'].items() if k != 'ok'}))
    cells = {(r['scenario'], r['seed'], r['policy'], r['cohort'], r['cls']): r for r in records}
    for r in records:
        fifo = cells[r['scenario'], r['seed'], 'fifo', r['cohort'], r['cls']]
        r['delta_vs_fifo_pp'] = r['on_time_pct'] - fifo['on_time_pct']
        key = ('control', r['seed'], r['policy'], r['cohort'], r['cls'])
        r['delta_vs_control_pp'] = r['on_time_pct'] - cells[key]['on_time_pct'] if key in cells else None
    with (out / 'paired.csv').open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument('--libpq', required=True, type=Path)
    p.add_argument('--out', required=True, type=Path)
    p.add_argument('--smoke-only', action='store_true')
    p.add_argument('--include-casa16', action='store_true')
    p.add_argument('--frozen-reference', type=Path, help='carry forward a previous archive’s reference and plans')
    args = p.parse_args()
    policies = (*POLICIES[:2], 'casa16', *POLICIES[2:]) if args.include_casa16 else POLICIES
    args.libpq = args.libpq.resolve()
    args.pg_port = PORT
    out = args.out.resolve()
    out.mkdir(parents=True)
    ref, costs, pg, snapshot = calibration(args)
    if args.frozen_reference:
        frozen = args.frozen_reference.resolve()
        origin = load(frozen / 'manifest.json')
        if pg != origin['postgres'] or snapshot != origin['snapshot']:
            raise ValueError('frozen reference database version or snapshot differs')
        ref = load(frozen / 'calibration.json')
    else:
        frozen = None
    from benchmark_e2e_admission import smoke_plan
    from e2e_pressure_proxy import POLICY_SETTINGS
    import numpy
    import sklearn
    sources = [*HERE.glob('e2e_*py'), HERE / 'benchmark_e2e_admission.py',
               HERE / 'benchmark_e2e_pressure.py', HERE / 'benchmark_live_admission.py',
               *sorted((ROOT / 'dbdefense').glob('*.py'))]
    dump(out / 'manifest.json', dict(postgres=pg, snapshot=snapshot, python=platform.python_version(),
         numpy=numpy.__version__, sklearn=sklearn.__version__, cpu_count=os.cpu_count(),
         platform=platform.platform(), slots=SLOTS, seeds=SEEDS, policies=policies,
         policy_settings={k: v for k, v in POLICY_SETTINGS.items() if k in policies},
         frozen_reference=None if frozen is None else dict(path=str(frozen), sha256=digest(frozen / 'calibration.json')),
         shadow_per_plan=SHADOW_COUNT, bins=BINS,
         max_shadow_per_bin=BIN_LIMIT, duration_seconds=DURATION, calibration_seed=42,
         retry='one full group retry, then halt on second invalid group',
         source_sha256={str(path.relative_to(ROOT)): digest(path) for path in sources}))
    refpath = out / 'calibration.json'
    dump(refpath, ref)
    smoke = out / 'smoke_plan.json'
    dump(smoke, smoke_plan())
    if not run_trial(args, out / 'smoke', smoke, refpath, 'fifo', smoke=True)['valid']:
        raise RuntimeError('end-to-end functional check failed')
    print('functional TCP check passed', flush=True)
    if args.smoke_only:
        return
    reports, index = [], []
    for i, seed in enumerate(SEEDS):
        if frozen is None:
            scenarios = build(seed, costs)
        else:
            scenarios = {}
            for name in ('control', 'e4_profile', 'e5_profile'):
                f = frozen / f'{name}-{seed}'
                scenarios[name] = load(f / 'plan.json'), None if name == 'control' else load(f / 'profile.json')
        for j, (scenario, (plan, profile)) in enumerate(scenarios.items()):
            directory = out / f'{scenario}-{seed}'
            directory.mkdir()
            if profile:
                dump(directory / 'profile.json', profile)
            path = directory / 'plan.json'
            dump(path, plan)
            flip = (i * 3 + j) % len(policies)
            order = policies[flip:] + policies[:flip]
            for attempt in (1, 2):
                group = [(scenario, seed, policy, run_trial(args, directory / f'{attempt}-{policy}',
                                                           path, refpath, policy)) for policy in order]
                failed = [policy for _, _, policy, report in group if not report['valid']]
                row = dict(scenario=scenario, seed=seed, attempt=attempt, order=order,
                           valid=not failed, failed=failed)
                index.append(row)
                dump(out / 'groups.json', index)
                print(row, flush=True)
                if not failed:
                    reports.extend(group)
                    paired_csv(out, reports)
                    break
            else:
                raise RuntimeError(f'invalid paired group after retry: {directory}')


if __name__ == '__main__':
    main()
