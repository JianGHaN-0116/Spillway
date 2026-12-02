"""Run the loopback client/proxy/PostgreSQL benchmark and archive paired evidence."""

import argparse
import csv
import hashlib
import json
import os
import platform
import socket
import statistics
import subprocess
import sys
import threading
import time
from dataclasses import asdict
from functools import lru_cache
from pathlib import Path

from benchmark_live_admission import (DURATION, ROOT, ROWS, SEEDS, Query, calibrate,
                                      planner_costs, workload)
from e2e_admission_audit import audit
from e2e_admission_proxy import CLOCK, POLICIES, ResultPostgres, wire

HERE = Path(__file__).resolve().parent
WAIT = .5
STATEMENT_MS = 1500
CLIENT_TIMEOUT = 2.25
SEND_LAG_LIMIT = .015
SEND_LAG_FRACTION = .01
STATUSES = {'ok', 'rejected', 'queue_timeout', 'statement_timeout', 'other_error'}


def dump(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n', encoding='utf-8')


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@lru_cache(maxsize=1)
def analytical_totals():
    totals = [0] * 1000
    for i in range(1, ROWS + 1):
        totals[i % 1000] += (i * 23) % 10000
    return totals


@lru_cache(maxsize=30)
def expected_aggregate(parameter):
    return {str(i): str(total) for i, total in enumerate(analytical_totals()) if i % 100 >= parameter}


def verify(q, rows):
    if q['analytical']:
        truth = expected_aggregate(q['parameter'])
        try:
            return len(rows) == len(truth) and dict(rows) == truth
        except (TypeError, ValueError):
            return False
    return rows == [[str(q['parameter'] * 23 % 10000)]]


def sleep_until(when):
    while (remaining := when - CLOCK()) > 0:
        if remaining > .0002:
            time.sleep(remaining - .0001)


def client(plan, port, hard_timeout):
    sys.setswitchinterval(.001)
    analytical_totals()
    for i in range(30):
        expected_aggregate(i)
    encoded = [wire({k: q[k] for k in ('id', 'analytical', 'parameter', 'identity', 'fixture')
                     if k in q}) for q in plan]
    records = [dict(id=q['id'], status='unsent', sent=None, received=None, verified=False) for q in plan]
    by_id = {q['id']: (q, log) for q, log in zip(plan, records)}
    errors = []
    acknowledgment = False
    seen = set()
    with socket.create_connection(('127.0.0.1', port), timeout=10) as conn:
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        with conn.makefile('rb') as reader:
            if json.loads(reader.readline(131072)) != {'ready': True}:
                raise RuntimeError('proxy not ready')
            conn.settimeout(None)
            zero = CLOCK() + .2

            def receive():
                nonlocal acknowledgment
                try:
                    while raw := reader.readline(131072):
                        timestamp = CLOCK() - zero
                        msg = json.loads(raw)
                        if msg == {'end': True}:
                            acknowledgment = True
                            break
                        rid, status = msg['id'], msg['status']
                        if rid not in by_id or rid in seen or status not in STATUSES:
                            raise ValueError(f'unexpected frame {rid!r}, {status!r}')
                        seen.add(rid)
                        q, log = by_id[rid]
                        if log['sent'] is None:
                            raise ValueError(f'{rid}: response received before send')
                        if timestamp - log['sent'] > q.get('client_limit', hard_timeout):
                            log.update(status='client_timeout', late_received=timestamp)
                            continue
                        verified = status == 'ok' and verify(q, msg.get('rows'))
                        log.update(status='other_error' if status == 'ok' and not verified else status,
                                   verified=verified, received=timestamp,
                                   response_bytes=len(raw))
                        if status == 'ok' and not verified:
                            log['error'] = 'result_mismatch'
                            errors.append(f'{rid}: result mismatch')
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    errors.append(f'receive: {exc}')

            thread = threading.Thread(target=receive)
            thread.start()
            try:
                for q, log, frame in zip(plan, records, encoded):
                    sleep_until(zero + q['at'])
                    log.update(sent=CLOCK() - zero, status='other_error')
                    conn.sendall(frame)
                conn.sendall(wire({'end': True}))
            except OSError as exc:
                errors.append(f'send: {exc}')
                try:
                    conn.shutdown(socket.SHUT_WR)
                except OSError:
                    pass
            thread.join(timeout=hard_timeout + WAIT + 5.)
            if thread.is_alive():
                conn.shutdown(socket.SHUT_RDWR)
                thread.join()
    if not acknowledgment:
        errors.append('missing end-of-trial acknowledgment')
    now = CLOCK() - zero
    for q, log in zip(plan, records):
        if log['sent'] is not None and q['id'] not in seen:
            if now - log['sent'] >= q.get('client_limit', hard_timeout):
                log['status'] = 'client_timeout'
            log['error'] = 'missing_frame'
    return dict(requests=records, errors=errors)


def calibration(args):
    db = ResultPostgres(args.libpq.resolve(), args.pg_port)
    conn = db.reader(STATEMENT_MS)
    try:
        version, _, _ = db.rows(conn, 'SELECT version()')
        snapshot, _, _ = db.rows(conn, 'SELECT count(*), min(id), max(id), '
                                  'count(*) FILTER (WHERE customer IS DISTINCT FROM id % 1000 '
                                  'OR category IS DISTINCT FROM id % 100 OR cents IS DISTINCT FROM '
                                  '(id * 23) % 10000 OR id IS NULL), count(DISTINCT id) '
                                  'FROM spillway_live_sales')
        if snapshot != [[str(ROWS), '1', str(ROWS), '0', str(ROWS)]]:
            raise ValueError(f'unexpected benchmark snapshot {snapshot}')
        samples = calibrate(db, conn)
        scores = planner_costs(db, conn)
    finally:
        db.lib.PQfinish(conn)
    costs = {cls: statistics.median(xs) for cls, xs in samples.items()}
    return (dict(calibration={'oltp': samples[False], 'olap': samples[True]},
                 scores=[[cls, param, cost] for (cls, param), cost in scores.items()],
                 fit_trace=[asdict(q) for q in workload(42, 'steady', costs)]),
            costs, version[0][0], snapshot[0])


def plans(seed, costs):
    base = []
    for number, q in enumerate(workload(seed, 'steady', costs)):
        base.append(dict(id=f'{seed}-{number:05d}', target=q.target, **asdict(q)))
    burst = sorted((dict(q, at=DURATION * .3 + q['at'] * .35) if q['analytical'] else dict(q)
                    for q in base), key=lambda q: q['at'])
    return {'steady': base, 'burst': burst}


def smoke_plan():
    rows = []
    for n, (kind, analytical, param, expected) in enumerate([
        ('', False, 17, 'ok'), ('', True, 11, 'ok'), ('reject', False, 23, 'rejected'),
        ('queue_timeout', False, 29, 'queue_timeout'),
        ('statement_timeout', False, 37, 'statement_timeout'),
        ('statement_timeout', False, 41, 'client_timeout'),
    ]):
        q = Query(n * .20, analytical, param)
        row = dict(id=f'smoke-{n}', **asdict(q), target=q.target, fixture=kind, expected=expected)
        if expected == 'client_timeout':
            row['client_limit'] = .005
        rows.append(row)
    return rows


def run_trial(args, folder, planpath, reference, policy, smoke=False):
    folder.mkdir(parents=True, exist_ok=False)
    wait, ms = (.04, 100) if smoke else (WAIT, STATEMENT_MS)
    config = dict(policy=policy, plan=str(planpath), plan_sha256=digest(planpath),
                  reference_sha256=digest(reference), queue_timeout=wait, statement_ms=ms,
                  slots=args.slots, client_timeout=CLIENT_TIMEOUT, protocol='TCP JSONL v1',
                  connections=1, smoke=smoke, send_lag_limit=SEND_LAG_LIMIT,
                  send_lag_fraction=SEND_LAG_FRACTION)
    dump(folder / 'config.json', config)
    command = [sys.executable, '-B', str(HERE / 'e2e_admission_proxy.py'),
               '--libpq', str(args.libpq.resolve()), '--pg-port', str(args.pg_port),
               '--reference', str(reference), '--output', str(folder / 'proxy.json'), '--policy', policy,
               '--slots', str(args.slots), '--wait', str(wait), '--statement-ms', str(ms)]
    if smoke:
        command.append('--smoke')
    ready = folder / 'proxy.stdout'
    with ready.open('wb') as out, (folder / 'proxy.stderr').open('wb') as err:
        proc = subprocess.Popen(command, stdout=out, stderr=err)
        try:
            until = CLOCK() + 90
            while not (raw := ready.read_bytes()):
                if proc.poll() is not None or CLOCK() > until:
                    raise RuntimeError(f'proxy startup failed ({proc.poll()}): {folder}')
                time.sleep(.025)
            port = json.loads(raw)['port']
            with (folder / 'client.stderr').open('wb') as client_err:
                subprocess.run([sys.executable, '-B', str(Path(__file__).resolve()), '--client-plan',
                                str(planpath), '--client-output', str(folder / 'client.json'),
                                '--client-port', str(port)], check=True, timeout=30, stderr=client_err)
            if proc.wait(timeout=15) != 0:
                raise RuntimeError(f'proxy failed ({proc.returncode}): {folder}')
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    plan, a, b = load(planpath), load(folder / 'client.json'), load(folder / 'proxy.json')
    report = audit(plan, a['requests'], b['requests'], send_lag_limit=SEND_LAG_LIMIT,
                   send_lag_fraction=SEND_LAG_FRACTION)
    report['proxy'].update(gate_checks=b['gate_checks'], gate_triggers=b['gate_triggers'],
                           max_running=b['max_running'])
    if a['errors']:
        report['errors'].extend(a['errors'])
        report['valid'] = False
    if smoke:
        actual = {row['id']: row['status'] for row in a['requests']}
        expected = {row['id']: row['expected'] for row in plan}
        if actual != expected:
            report['errors'].append(f'fixture mismatch: {actual} != {expected}')
            report['valid'] = False
    dump(folder / 'audit.json', report)
    return report


def export(folder, reports):
    if not reports:
        return
    base = {(s, seed): r for s, seed, policy, r in reports if policy == 'fifo'}
    table = []
    for scenario, seed, policy, report in reports:
        for name, label in [('transactional', 'oltp'), ('analytical', 'olap')]:
            entry = report['categories'][name]
            score = entry['within_target'] / entry['planned']
            ref = base[scenario, seed]['categories'][name]
            table.append(dict(scenario=scenario, seed=seed, policy=policy, cls=label,
                              planned=entry['planned'], sent=entry['sent'], success=entry['success'],
                              within_target=entry['within_target'], on_time_pct=100 * score,
                              completion_sent_pct=100 * entry['success'] / entry['sent'] if entry['sent'] else None,
                              delta_vs_fifo_pp=100 * (score - ref['within_target'] / ref['planned']),
                              success_p99_ms=1000 * entry['success_p99'] if entry['success_p99'] is not None else None,
                              **{k: entry['status_counts'].get(k, 0) for k in
                                 ('rejected', 'queue_timeout', 'statement_timeout', 'client_timeout', 'other_error', 'unsent')}))
    with (folder / 'paired.csv').open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=list(table[0]))
        writer.writeheader()
        writer.writerows(table)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--libpq', type=Path)
    p.add_argument('--pg-port', type=int, default=55439)
    p.add_argument('--out', type=Path)
    p.add_argument('--slots', type=int, default=8)
    p.add_argument('--smoke-only', action='store_true')
    p.add_argument('--client-plan', type=Path, help=argparse.SUPPRESS)
    p.add_argument('--client-port', type=int, help=argparse.SUPPRESS)
    p.add_argument('--client-output', type=Path, help=argparse.SUPPRESS)
    args = p.parse_args()
    if args.client_plan:
        dump(args.client_output, client(load(args.client_plan), args.client_port, CLIENT_TIMEOUT))
        return
    if not args.libpq or not args.out or args.slots < 2:
        p.error('requires --libpq, --out (new directory) and at least 2 slots')
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    ref, costs, pg_version, snapshot = calibration(args)
    import numpy
    import sklearn
    source = [Path(__file__), HERE / 'e2e_admission_proxy.py', HERE / 'e2e_admission_audit.py',
              HERE / 'benchmark_live_admission.py', *sorted((ROOT / 'dbdefense').glob('*.py'))]
    dump(out / 'manifest.json', dict(pg_version=pg_version, snapshot=snapshot, python=platform.python_version(),
         platform=platform.platform(), cpu_count=os.cpu_count(), numpy=numpy.__version__, sklearn=sklearn.__version__,
         seeds=SEEDS, policies=POLICIES, slots=args.slots, smoke_only=args.smoke_only,
         calibration_seed=42, duration=DURATION, retry_policy='one full-group retry, same order and plan; abort on failure',
         source_sha256={str(path.resolve().relative_to(ROOT)): digest(path) for path in source}))
    reference = out / 'reference.json'
    dump(reference, ref)
    planpath = out / 'smoke_plan.json'
    dump(planpath, smoke_plan())
    report = run_trial(args, out / 'smoke', planpath, reference, 'fifo', smoke=True)
    if not report['valid']:
        raise RuntimeError(f"smoke failed: {report['errors']}; {report['schedule']}")
    print('smoke: valid', flush=True)
    if args.smoke_only:
        return
    reports, index = [], []
    for si, seed in enumerate(SEEDS):
        for sj, (scenario, plan) in enumerate(plans(seed, costs).items()):
            group = out / f'{scenario}-{seed}'
            group.mkdir()
            planpath = group / 'plan.json'
            dump(planpath, plan)
            shift = (si * 2 + sj) % len(POLICIES)
            order = POLICIES[shift:] + POLICIES[:shift]
            for attempt in (1, 2):
                suite = [(scenario, seed, policy, run_trial(args, group / f'{attempt}-{policy}',
                          planpath, reference, policy)) for policy in order]
                valid = all(r['valid'] for _, _, _, r in suite)
                index.append(dict(scenario=scenario, seed=seed, attempt=attempt, order=order,
                                  valid=valid, failed=[p for _, _, p, r in suite if not r['valid']]))
                dump(out / 'groups.json', index)
                print(f'{scenario} {seed} attempt {attempt}: {index[-1]}', flush=True)
                if valid:
                    reports.extend(suite)
                    export(out, reports)
                    break
            else:
                raise RuntimeError(f'invalid paired group after retry: {group}')


if __name__ == '__main__':
    main()
