"""Frozen calibration and held-out benign TCP mechanism/strong baseline experiments."""
import argparse
import csv
import json
import platform
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from statistics import mean

from benchmark_e2e_admission import (ROOT, calibration, digest, dump, load, plans, smoke_plan,
                                      SEND_LAG_LIMIT, SEND_LAG_FRACTION, CLIENT_TIMEOUT)
from e2e_admission_audit import audit
from e2e_mechanism_summary import summarize
from evidence_mechanism_proxy import CORE, BASELINES
from dbdefense import config

HERE = Path(__file__).resolve().parent
CAL_SEEDS = (41, 43)
EVAL_SEEDS = (100, 200, 300)
SLOTS, PORT = 8, 55439
POLICIES = (*CORE, *BASELINES)


def reference(base, online, folder):
    file = folder / 'reference.json'
    dump(file, dict(base, online=online))
    return file


def run(args, out, plan_path, ref, policy, smoke=False):
    out.mkdir(parents=True)
    wait, ms = (.04, 100) if smoke else (.5, 1500)
    dump(out / 'config.json', dict(policy=policy, slots=SLOTS, queue_timeout=wait, statement_ms=ms,
                                  client_timeout=CLIENT_TIMEOUT, plan_sha256=digest(plan_path),
                                  reference_sha256=digest(ref), smoke=smoke))
    command = [sys.executable, '-B', str(HERE / 'evidence_mechanism_proxy.py'), '--policy', policy,
               '--libpq', str(args.libpq.resolve()), '--pg-port', str(PORT), '--reference', str(ref),
               '--output', str(out / 'proxy.json'), '--slots', str(SLOTS), '--wait', str(wait),
               '--statement-ms', str(ms)]
    if smoke:
        command.append('--smoke')
    status = out / 'proxy.stdout'
    with status.open('wb') as stdout, (out / 'proxy.stderr').open('wb') as err:
        with subprocess.Popen(command, stdout=stdout, stderr=err) as proc:
            try:
                until = time.monotonic() + 90
                while b'\n' not in (raw := status.read_bytes()):
                    if proc.poll() is not None or time.monotonic() > until:
                        raise RuntimeError(f'proxy startup failed: {out}')
                    time.sleep(.02)
                port = json.loads(raw)['port']
                with (out / 'client.stderr').open('wb') as cerr:
                    subprocess.run([sys.executable, '-B', str(HERE / 'benchmark_e2e_admission.py'),
                                    '--client-plan', str(plan_path), '--client-output', str(out / 'client.json'),
                                    '--client-port', str(port)], check=True, stderr=cerr, timeout=30)
                if proc.wait(timeout=15):
                    raise RuntimeError(f'proxy failed: {out}')
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
    p, c, x = (load(f) for f in (plan_path, out/'client.json', out/'proxy.json'))
    report = audit(p, c['requests'], x['requests'], send_lag_limit=SEND_LAG_LIMIT,
                   send_lag_fraction=SEND_LAG_FRACTION)
    report['proxy'].update({k: v for k, v in x.items() if k != 'requests'})
    if c['errors'] or x['max_running'] > SLOTS:
        report['valid'] = False
        report['errors'] += c['errors']
    if smoke and {x['id']: x['status'] for x in c['requests']} != {q['id']: q['expected'] for q in p}:
        report['valid'] = False
        report['errors'].append('functional statuses mismatch')
    dump(out / 'audit.json', report)
    return report


def quality(report):
    c = report['categories']
    cats = [c[k] for k in ('transactional', 'analytical')]
    return (mean(x['by_plan']['within_target'] for x in cats),
            min(x['by_plan']['within_target'] for x in cats),
            mean(x['by_plan']['success'] for x in cats))


DEFAULT = dict(spillway={'bands': [config.THETA_LOW, config.THETA_HIGH], 'discount': config.TRUST_DISCOUNT},
               bouncer={'service_window': .5, 'fairness': {'window_seconds': 1., 'allowance': .10, 'alpha': .1}})


def candidate_options():
    s, b = DEFAULT['spillway'], DEFAULT['bouncer']
    yield 'spillway', 'full', [dict(s), dict(s, bands=[s['bands'][0] + .05, s['bands'][1]])]
    yield 'base', 'bouncer', [dict(b), dict(b, service_window=.25)]
    yield 'aa', 'bouncer_aa', [dict(b['fairness']), dict(b['fairness'], allowance=.25)]
    yield 'htu', 'bouncer_htu', [dict(b['fairness']), dict(b['fairness'], alpha=.30)]


def online_from(chosen, seed):
    base = dict(chosen.get('base', DEFAULT['bouncer']))
    base.update(fairness_aa=chosen.get('aa', DEFAULT['bouncer']['fairness']),
                fairness_htu=chosen.get('htu', DEFAULT['bouncer']['fairness']))
    return dict(seed=seed, spillway=chosen.get('spillway', DEFAULT['spillway']), bouncer=base)


def calibrate_online(args, out, base, costs):
    chosen, index = {}, []
    for name, policy, candidates in candidate_options():
        scores = [[] for _ in candidates]
        for seed in CAL_SEEDS:
            directory = out / 'online_calibration' / name / str(seed)
            directory.mkdir(parents=True)
            plan_path = directory / 'plan.json'
            dump(plan_path, plans(seed, costs)['burst'])
            order = list(range(len(candidates)))
            if seed == CAL_SEEDS[-1]:
                order.reverse()
            for attempt in (1, 2):
                trial = []
                for i in order:
                    folder = directory / f'{attempt}-candidate-{i}'
                    folder.mkdir()
                    ref = reference(base, online_from(dict(chosen, **{name: candidates[i]}), seed), folder)
                    result = run(args, folder / 'trial', plan_path, ref, policy)
                    trial.append((i, result))
                if all(r['valid'] for _, r in trial):
                    for i, r in trial:
                        scores[i].append(quality(r))
                    break
            else:
                raise RuntimeError(f'invalid online calibration: {name} seed={seed}')
        average = [tuple(mean(row[k] for row in group) for k in range(3)) for group in scores]
        winner = max(range(len(scores)), key=lambda i: (average[i], -i))
        chosen[name] = candidates[winner]
        index.append(dict(component=name, policy=policy, candidates=candidates, scores=scores,
                          average=average, winner=winner))
        dump(out / 'calibration_selection.json', index)
        print('frozen', name, winner, average, flush=True)
    return chosen


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--libpq', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    args = p.parse_args()
    args.pg_port = PORT
    out = args.out.resolve()
    out.mkdir(parents=True)
    base, costs, pg, snapshot = calibration(args)
    import numpy
    import sklearn
    tracked = [Path(__file__), HERE/'e2e_mechanism_summary.py', HERE/'evidence_mechanism_proxy.py',
               HERE/'evidence_bouncer.py', HERE/'e2e_admission_proxy.py', HERE/'e2e_pressure_proxy.py',
               HERE/'benchmark_e2e_admission.py', HERE/'benchmark_live_admission.py', HERE/'e2e_admission_audit.py',
               *sorted((ROOT/'dbdefense').glob('*.py'))]
    dump(out/'manifest.json', dict(pg=pg, snapshot=snapshot, python=platform.python_version(),
         platform=platform.platform(), numpy=numpy.__version__, sklearn=sklearn.__version__,
         ports='loopback only', slots=SLOTS, model_fit_seed=42, calibration_seeds=CAL_SEEDS,
         holdout_seeds=EVAL_SEEDS, policies=POLICIES, gate_isolation_discount=CORE,
         selector=['mean class on-time', 'minimum class on-time', 'mean class completion', 'first on tie'],
         source_sha256={str(f.resolve().relative_to(ROOT)): digest(f) for f in tracked}))
    dump(out/'model_and_cost_reference.json', base)
    smoke = out/'smoke_plan.json'
    dump(smoke, smoke_plan())
    ref = reference(base, online_from({}, 0), out)
    if not run(args, out/'smoke', smoke, ref, 'fifo', smoke=True)['valid']:
        raise RuntimeError('TCP functional check failed')
    chosen = calibrate_online(args, out, base, costs)
    dump(out/'frozen_online.json', chosen)
    groups = []
    for n, seed in enumerate(EVAL_SEEDS):
        for j, (workload, plan) in enumerate(plans(seed, costs).items()):
            folder = out/'heldout'/f'{workload}-{seed}'
            folder.mkdir(parents=True)
            plan_path = folder/'plan.json'
            dump(plan_path, plan)
            ref = reference(base, online_from(chosen, seed), folder)
            shift = (n * 2 + j) % len(POLICIES)
            order = POLICIES[shift:] + POLICIES[:shift]
            for attempt in (1, 2):
                failed = [policy for policy in order if not run(args, folder/f'{attempt}-{policy}',
                                                               plan_path, ref, policy)['valid']]
                row = dict(seed=seed, workload=workload, attempt=attempt, order=order, valid=not failed, failed=failed)
                groups.append(row)
                dump(out/'heldout_groups.json', groups)
                print(row, flush=True)
                if not failed:
                    break
            else:
                raise RuntimeError(f'invalid held-out group {folder}')
    summarize(out)


if __name__ == '__main__':
    main()
