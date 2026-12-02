"""Recompute the prospective PostgreSQL experiment from archived request logs."""
import argparse
import csv
from math import isclose
from pathlib import Path

from benchmark_e2e_admission import SEND_LAG_LIMIT, SEND_LAG_FRACTION, digest, load
from benchmark_online_holdout import metrics
from e2e_admission_audit import audit


def check_trial(folder, plan, reference, policy, row, slots):
    client, proxy, config, saved = (load(folder/name) for name in
                                    ('client.json', 'proxy.json', 'config.json', 'audit.json'))
    report = audit(load(plan), client['requests'], proxy['requests'],
                   send_lag_limit=SEND_LAG_LIMIT, send_lag_fraction=SEND_LAG_FRACTION)
    if (not report['valid'] or client['errors'] or proxy['max_running'] > slots
            or config['policy'] != policy or config['plan_sha256'] != digest(plan)
            or config['reference_sha256'] != digest(reference)
            or row['plan_sha256'] != digest(plan) or report['categories'] != saved['categories']):
        raise ValueError(f'Mismatched or invalid trial: {folder}')
    for k, v in metrics(report).items():
        if v is None and row[k] == '':
            continue
        if not isclose(float(row[k]), v, rel_tol=1e-12):
            raise ValueError(f'Mismatched metric {k}: {folder}')
    return report['categories']['all']['planned']


def main(root):
    manifest = load(root/'manifest.json')
    selected = load(root/'validation_selection.json')
    frozen = load(root/'frozen_online.json')
    grid = [tuple(x) for x in manifest['grid']]
    with (root/'validation.csv').open(newline='') as f:
        validation = list(csv.DictReader(f))
    with (root/'heldout.csv').open(newline='') as f:
        heldout = list(csv.DictReader(f))
    observations = {}
    for row in validation:
        seed = int(row['seed'])
        point = float(row['theta_high']), float(row['fast_share'])
        path = root/'validation'/str(seed)
        trial = path/f"{row['attempt']}-{grid.index(point)}"
        params = load(trial/'reference.json')['online']['spillway']
        if (params['bands'][1], params['fast_share']) != point or (seed, point) in observations:
            raise ValueError(f'Wrong validation parameters or duplicate row: {trial}')
        check_trial(trial/'run', path/'plan.json', trial/'reference.json', 'full', row, manifest['slots'])
        observations[seed, point] = float(row['oltp_ontime']), float(row['olap_ontime'])
    seeds = manifest['validation_seeds']
    if set(observations) != {(s, p) for s in seeds for p in grid}:
        raise ValueError('Incomplete validation grid')
    floor = manifest['oltp_target']
    candidates = []
    for i, point in enumerate(grid):
        oltp, olap = zip(*(observations[s, point] for s in seeds))
        candidates.append((min(oltp) >= floor, min(oltp), sum(olap), sum(oltp), -i))
    winner = max(range(len(grid)), key=lambda i: (1, candidates[i][2], candidates[i][3], -i)
                 if candidates[i][0] else (0, candidates[i][1], candidates[i][2], -i))
    fp = frozen['spillway']
    if winner != selected['winner'] or grid[winner] != (fp['bands'][1], fp['fast_share']):
        raise ValueError('Frozen winner does not match the preregistered selector')
    studies = set()
    planned = 0
    for row in heldout:
        seed, workload, policy = int(row['seed']), row['workload'], row['policy']
        if (seed, workload, policy) in studies:
            raise ValueError('Duplicate holdout')
        studies.add((seed, workload, policy))
        path = root/'heldout'/f'{workload}-{seed}'
        reference = path/'reference.json'
        online = load(reference)['online']
        if (online['seed'] != seed or online['spillway'] != fp
                or any(online['bouncer'][k] != v for k, v in frozen['base'].items())
                or any(online['bouncer']['fairness_'+m] != frozen[m] for m in ('aa', 'htu'))
                or row['reference_sha256'] != digest(reference)):
            raise ValueError(f'Holdout configuration drift: {path}')
        planned += check_trial(path/f"{row['attempt']}-{policy}", path/'plan.json', reference, policy, row,
                               manifest['slots'])
    if studies != {(s, w, p) for s in manifest['holdout_seeds'] for w in manifest['workloads']
                   for p in manifest['policies']} or set(seeds) & set(manifest['holdout_seeds']):
        raise ValueError('Incomplete or intersecting holdouts')
    print(f'Verified {len(validation)} validation trials, {len(heldout)} holdout trials and {planned} holdout requests.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    main(parser.parse_args().archive)
