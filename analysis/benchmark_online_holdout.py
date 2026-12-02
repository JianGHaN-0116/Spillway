"""Prospective benign TCP validation and paired PostgreSQL holdout."""
import argparse
import itertools
import platform
from pathlib import Path
from statistics import mean

from benchmark_e2e_admission import calibration
from benchmark_evidence_mechanisms import (
    CORE, DEFAULT, HERE, PORT, ROOT, SLOTS, digest, dump, load, online_from, plans, reference, run, smoke_plan,
)
from e2e_mechanism_summary import write_csv

VALIDATION = (71, 73)
HOLDOUT = (811, 823, 839)
GRID = tuple(itertools.product((.55, .65, .75), (.25, .40, .65)))
POLICIES = ('fifo', 'bouncer', 'bouncer_aa', 'bouncer_htu', 'full',
            *(p for p in CORE if p != 'full'))
TARGET = .95
TRAINING = ROOT / 'results/evidence_mechanisms_20261125_retry/model_and_cost_reference.json'
PRIOR_BASELINES = ROOT / 'results/evidence_mechanisms_20261125_retry/frozen_online.json'


def metrics(report):
    transactional, analytical, total = (report['categories'][c] for c in
                                         ('transactional', 'analytical', 'all'))
    return dict(oltp_ontime=transactional['within_target'] / transactional['planned'],
                olap_ontime=analytical['within_target'] / analytical['planned'],
                completion=total['success'] / total['planned'],
                p99_ms=None if total['success_p99'] is None else 1000 * total['success_p99'],
                oltp_planned=transactional['planned'], olap_planned=analytical['planned'])


def setting(theta, share):
    return dict(bands=[DEFAULT['spillway']['bands'][0], theta], fast_share=share,
                discount=DEFAULT['spillway']['discount'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--libpq', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    args.pg_port = PORT
    out = args.out.resolve()
    out.mkdir(parents=True)
    base, costs, pg, snapshot = calibration(args)
    old = load(TRAINING)
    if base['scores'] != old['scores']:
        raise ValueError('Planner reference changed since benign model fitting')
    base['fit_trace'] = old['fit_trace']
    prior = load(PRIOR_BASELINES)
    chosen = {key: prior[key] for key in ('base', 'aa', 'htu')}
    chosen['base']['fixed_windows'] = True
    tracked = [*sorted(HERE.glob('*.py')), *sorted((ROOT/'dbdefense').glob('*.py'))]
    dump(out/'manifest.json', dict(pg=pg, platform=platform.platform(), python=platform.python_version(),
         snapshot=snapshot, slots=SLOTS, validation_seeds=VALIDATION, holdout_seeds=HOLDOUT,
         workloads=['steady', 'burst'], policies=POLICIES, validation_workload='burst',
         grid=GRID, oltp_target=TARGET, selector='Both seeds >= target, then max mean OLAP, then mean OLTP, then first preset. If none feasible, max worst OLTP, then mean OLAP, then first preset.',
         retry='Repeat whole paired group at most once, same plan and order, only for protocol audit failure',
         training_source=str(TRAINING.relative_to(ROOT)), training_sha256=digest(TRAINING),
         prior_baseline_source=str(PRIOR_BASELINES.relative_to(ROOT)), prior_baseline_sha256=digest(PRIOR_BASELINES),
         source_sha256={f.relative_to(ROOT).as_posix(): digest(f) for f in tracked}))
    dump(out/'model_and_cost_reference.json', base)
    smoke = out/'smoke_plan.json'
    dump(smoke, smoke_plan())
    ref = reference(base, online_from(chosen, 0), out)
    if not run(args, out/'smoke', smoke, ref, 'fifo', smoke=True)['valid']:
        raise RuntimeError('TCP functional check failed')
    validated = []
    for seed in VALIDATION:
        folder = out/'validation'/str(seed)
        folder.mkdir(parents=True)
        plan = folder/'plan.json'
        dump(plan, plans(seed, costs)['burst'])
        order = list(enumerate(GRID))
        if seed == VALIDATION[-1]:
            order.reverse()
        for attempt in (1, 2):
            rows, valid = [], True
            for index, (theta, share) in order:
                trial = folder/f'{attempt}-{index}'
                trial.mkdir()
                ref = reference(base, online_from(dict(chosen, spillway=setting(theta, share)), seed), trial)
                result = run(args, trial/'run', plan, ref, 'full')
                valid &= result['valid']
                rows.append(dict(seed=seed, theta_high=theta, fast_share=share, attempt=attempt,
                                 plan_sha256=digest(plan), **metrics(result)))
            if valid:
                validated.extend(rows)
                break
        else:
            raise RuntimeError(f'invalid validation group {folder}')
    write_csv(out/'validation.csv', validated)
    pairs = [[r for r in validated if (r['theta_high'], r['fast_share']) == point] for point in GRID]
    minimum_oltp = [min(r['oltp_ontime'] for r in group) for group in pairs]
    mean_olap = [mean(r['olap_ontime'] for r in group) for group in pairs]
    mean_oltp = [mean(r['oltp_ontime'] for r in group) for group in pairs]
    feasible = [i for i, value in enumerate(minimum_oltp) if value >= TARGET]
    winner = (max(feasible, key=lambda i: (mean_olap[i], mean_oltp[i], -i)) if feasible else
              max(range(len(GRID)), key=lambda i: (minimum_oltp[i], mean_olap[i], -i)))
    chosen['spillway'] = setting(*GRID[winner])
    dump(out/'validation_selection.json', dict(winner=winner, feasible=feasible, grid=GRID,
         minimum_oltp=minimum_oltp, mean_olap=mean_olap, mean_oltp=mean_oltp))
    dump(out/'frozen_online.json', chosen)
    print('Frozen:', chosen, 'validation OLTP/OLAP', mean_oltp[winner], mean_olap[winner], flush=True)
    heldout, groups = [], []
    for i, seed in enumerate(HOLDOUT):
        for j, (workload, plan) in enumerate(plans(seed, costs).items()):
            folder = out/'heldout'/f'{workload}-{seed}'
            folder.mkdir(parents=True)
            planfile = folder/'plan.json'
            dump(planfile, plan)
            ref = reference(base, online_from(chosen, seed), folder)
            offset = (3 * i + j) % len(POLICIES)
            order = POLICIES[offset:] + POLICIES[:offset]
            for attempt in (1, 2):
                rows, failed = [], []
                for policy in order:
                    result = run(args, folder/f'{attempt}-{policy}', planfile, ref, policy)
                    if not result['valid']:
                        failed.append(policy)
                    rows.append(dict(workload=workload, seed=seed, policy=policy, attempt=attempt,
                                     plan_sha256=digest(planfile), reference_sha256=digest(ref),
                                     **metrics(result)))
                groups.append(dict(workload=workload, seed=seed, attempt=attempt, order=order, failed=failed))
                dump(out/'heldout_groups.json', groups)
                print(groups[-1], flush=True)
                if not failed:
                    heldout.extend(rows)
                    write_csv(out/'heldout.csv', heldout)
                    break
            else:
                raise RuntimeError(f'invalid heldout group {folder}')


if __name__ == '__main__':
    main()
