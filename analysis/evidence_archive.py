#!/usr/bin/env python3
"""Decompose existing E4/E5 reply archives. Only reads stored data; no traffic or DB access."""
import argparse
import csv
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ('E4_lowcost', 'E5_highcost')
TARGETS = {'OLTP': 50, 'OLAP': 400}  # ms; comparative SLOs, not archive hard deadlines
BUCKETS = ('rejected', 'undispatched_queue_timeout', 'post_dispatch_timeout_failure',
           'completed_db_work', 'unresolved')
TIMING = ('t_send', 'e2e_ms', 't_arr', 't_disp', 't_thread', 't_end', 'lat_ms', 'db_ms')
TOL_MS = 0.002  # proxy serialization rounds lat_ms to 0.001 ms


def specs():
    for s in SCENARIOS:
        for p in ('none', 'qps', 'anomaly', 'autoencoder', 'cost', 'proposed'):
            yield s, p, 'primary', 'summary_primary.csv', None
        for p in ('proposed', 'cost_fair_revision', 'cost_rate_revision', 'cost_anomaly_revision'):
            yield s, p, 'revision', 'summary.csv', None
        for p in ('cost_my', 'proposed_my'):
            yield s, p, 'mysql', 'summary_mysql.csv', None
        for seed in (100, 200, 300):
            yield s, f'proposed_s{seed}', 'repeat', 'paper_repeats.csv', seed


def num(x, lo=0):
    return type(x) in (int, float) and math.isfinite(x) and x >= lo


def stamp(x):
    return num(x) and x > 0


def state(r, k):
    if k not in r:
        return 'absent'
    if r[k] is None:
        return 'null'
    return ('valid' if (stamp(r[k]) if k.startswith('t_') else num(r[k])) else 'invalid')


def dispatch_evidence(r):
    states = [state(r, k) for k in ('t_disp', 't_thread', 'db_ms')]
    if states[0] == 'valid':
        return 'dispatch_timestamp'
    if 'valid' in states[1:]:
        return 'execution_evidence'
    if states[0] == 'null' and 'invalid' not in states and r.get('queue') in ('H', 'M', 'L'):
        return 'queue_and_explicit_null'
    return 'unresolved'


def classify(r):
    status = r['status']
    dispatch = dispatch_evidence(r)
    if status == 'rejected':
        return 'rejected'
    if status == 'ok':
        return 'completed_db_work'
    if status in ('timeout', 'error', 'failed', 'failure'):
        if dispatch in ('dispatch_timestamp', 'execution_evidence'):
            return 'post_dispatch_timeout_failure'
        if status == 'timeout' and dispatch == 'queue_and_explicit_null':
            return 'undispatched_queue_timeout'
    return 'unresolved'


def p99(values):
    if not values:
        return None
    return sorted(values)[round(.99 * (len(values) - 1))]  # legacy paper percentile


def clock_checks(r, c):
    def compare(a, b, key):
        if stamp(a) and stamp(b):
            c[key + '_comparable'] += 1
            c[key + '_violations'] += (a - b) * 1000 > TOL_MS

    send, arr, disp, thread, end = (r.get(x) for x in ('t_send', 't_arr', 't_disp', 't_thread', 't_end'))
    e2e, lat, db = (r.get(x) for x in ('e2e_ms', 'lat_ms', 'db_ms'))
    compare(send, arr, 'cross_send_after_arrival')
    compare(end, send + e2e / 1000 if stamp(send) and num(e2e) else None,
            'cross_end_after_inferred_client_receive')
    compare(arr, disp, 'proxy_arrival_after_dispatch')
    compare(disp, thread, 'proxy_dispatch_after_thread')
    compare(thread, end, 'proxy_thread_after_end')
    compare(arr, end, 'proxy_arrival_after_end')
    if stamp(arr) and stamp(end) and num(lat):
        c['proxy_lat_vs_end_minus_arrival_comparable'] += 1
        c['proxy_lat_vs_end_minus_arrival_violations'] += abs((end - arr) * 1000 - lat) > TOL_MS
    if stamp(thread) and stamp(end) and num(db):
        c['db_vs_thread_to_end_comparable'] += 1
        c['db_vs_thread_to_end_violations'] += db - (end - thread) * 1000 > TOL_MS
    if num(e2e) and num(lat):
        c['client_elapsed_vs_proxy_elapsed_comparable'] += 1
        c['client_elapsed_vs_proxy_elapsed_violations'] += lat - e2e > TOL_MS


def parse_archive(root, run):
    raw = root / 'results/raw'
    meta_path = raw / f'{run}.meta.json'
    paths = sorted(raw.glob(f'{run}.c*.jsonl'))
    if not meta_path.is_file() or [p.name for p in paths] != [f'{run}.c{i}.jsonl' for i in range(3)]:
        return None, {'missing_or_incomplete': True,
                      'meta_path': meta_path.relative_to(root).as_posix(),
                      'found_shards': [p.relative_to(root).as_posix() for p in paths]}
    meta_bytes = meta_path.read_bytes()
    meta = json.loads(meta_bytes)
    warmup, duration = (meta[k] for k in ('warmup', 'duration'))
    if not num(warmup) or not num(duration) or duration <= warmup:
        raise ValueError(f'invalid window: {run}')
    records, shards = [], []
    for path in paths:
        hash_ = hashlib.sha256()
        qids = set()
        with path.open('rb') as stream:
            header = stream.readline()
            hash_.update(header)
            h = json.loads(header)['meta']
            if h['tag'] != run or h['mode'] not in ('oltp', 'olap', 'attack'):
                raise ValueError(f'bad shard header: {path}')
            for line, data in enumerate(stream, 2):
                hash_.update(data)
                r = json.loads(data)
                if r['qid'] in qids or r['atk'] != int(h['mode'] == 'attack') or not stamp(r['t_send']):
                    raise ValueError(f'duplicate qid, cohort mismatch or invalid send clock: {path}:{line}')
                qids.add(r['qid'])
                records.append(r)
        sent, notsent = h.get('sent'), h.get('notsent')
        sent_candidate = sent - notsent if num(sent) and num(notsent) else None
        gap = sent_candidate - len(qids) if sent_candidate is not None else None
        if gap is not None and gap < 0:
            raise ValueError(f'archive record count exceeds client attempted count: {path}')
        shards.append({'path': path.relative_to(root).as_posix(), 'sha256': hash_.hexdigest(),
                       'bytes': path.stat().st_size, 'mode': h['mode'], 'header_start_wall_s': h.get('start'),
                       'header_planned_counter': sent, 'header_notsent': notsent,
                       'attempted_all_window': sent_candidate, 'records_all_window': len(qids),
                       'attempted_without_record_all_window': gap})
    if {s['mode'] for s in shards} != {'oltp', 'olap', 'attack'}:
        raise ValueError(f'missing cohort: {run}')
    t0 = min(r['t_send'] for r in records)
    lo, hi = t0 + warmup, t0 + duration
    window = [r for r in records if lo <= r['t_send'] <= hi]
    return window, {'meta_path': meta_path.relative_to(root).as_posix(), 'meta_sha256': hashlib.sha256(meta_bytes).hexdigest(),
                    'meta': meta, 'min_recorded_send_wall_s': t0, 'window_closed_wall_s': [lo, hi],
                    'shards': shards, 'measured_window_response_records': len(window)}


def legal_class(r):
    tpl = r.get('tpl') or ''
    return 'OLTP' if tpl.startswith('oltp_') else 'OLAP' if tpl.startswith('olap_') else 'unknown'


def reduce_archive(records):
    attack, legal = defaultdict(list), defaultdict(list)
    counters = defaultdict(Counter)
    clocks = defaultdict(Counter)
    atk_status = Counter()
    legal_status = Counter()
    for r in records:
        status = r['status']
        if r['atk']:
            k = classify(r)
            attack[k].append(r)
            atk_status[status] += 1
            group = f'attack/{k}'
        else:
            cls = legal_class(r)
            legal[cls].append(r)
            legal_status[status] += 1
            group = f'legit/{cls}'
        for field in TIMING:
            counters[group][f'{field}:{state(r, field)}'] += 1
        counters[group][f'status:{status}'] += 1
        if r['atk']:
            counters[group][f'dispatch:{dispatch_evidence(r)}'] += 1
        clock_checks(r, clocks[group])
    lok = [r for rs in legal.values() for r in rs if r['status'] == 'ok']
    counts = {'n_atk': sum(atk_status.values()), 'atk_ok': atk_status['ok'],
              'atk_rej': atk_status['rejected'], 'atk_to': atk_status['timeout'],
              'n_legit': sum(legal_status.values()), 'legit_ok': legal_status['ok'],
              'legit_rej': legal_status['rejected'], 'legit_to': legal_status['timeout'],
              'legit_err': legal_status['error'], 'n_cheap': len(legal['OLTP']),
              'n_costly': len(legal['OLAP'])}
    checks = dict(counts, P99=p99([r['e2e_ms'] for r in lok if num(r.get('e2e_ms'))]))
    if counts['n_legit']:
        checks['SQR'] = counts['legit_ok'] / counts['n_legit']
    if counts['n_atk']:
        checks['DR'] = (counts['atk_rej'] + counts['atk_to']) / counts['n_atk']
    for cls, prefix in [('OLTP', 'cheap'), ('OLAP', 'costly')]:
        rs = legal[cls]
        ok = [r for r in rs if r['status'] == 'ok']
        if rs:
            checks[f'{prefix}_SQR'] = len(ok) / len(rs)
        if ok:
            checks[f'{prefix}_P99'] = p99([r['e2e_ms'] for r in ok if num(r.get('e2e_ms'))])
    return attack, legal, dict(counters), dict(clocks), checks


def db_stats(rs):
    db_values = [r['db_ms'] for r in rs if num(r.get('db_ms'))]
    n = len(db_values)
    observed = math.fsum(db_values) / 1000 if n else None
    return {'db_timed_count': n, 'db_missing_or_invalid_count': len(rs) - n,
            'db_observed_seconds': observed,
            'db_complete_seconds': (observed if n else 0.0) if n == len(rs) else None}


def legal_metrics(rs, target):
    ok = [r for r in rs if r['status'] == 'ok']
    vals = [r['e2e_ms'] for r in ok if num(r.get('e2e_ms'))]
    known = sum(v <= target for v in vals)
    unknown = len(ok) - len(vals)
    n = len(rs)
    return {'archived_replies': n, 'completed': len(ok), 'final_completion_rate': len(ok) / n if n else None,
            'known_on_time': known, 'successful_timing_unknown': unknown,
            'on_time_rate': known / n if n and not unknown else None,
            'on_time_rate_lower': known / n if n else None,
            'on_time_rate_upper': (known + unknown) / n if n else None,
            'success_timed_count': len(vals), 'success_p99_ms': p99(vals) if not unknown else None,
            'observed_subset_success_p99_ms': p99(vals)}


def mismatch(checks, ref):
    return {key: {'raw': got, 'summary': float(ref[key])} for key, got in checks.items()
            if key in ref and ref[key] != '' and (got is None or not math.isclose(got, float(ref[key]),
                                                                                 rel_tol=1e-8, abs_tol=1e-8))}


def dump_csv(path, rows):
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with path.open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    args = parser.parse_args()
    root = args.root.resolve()
    out = root / 'results'
    refs, cached = {}, {}
    attack_output, legal_output, db_output = [], [], []
    index = {'format_version': 1, 'window': 'closed [minimum recorded t_send + meta.warmup, + meta.duration]',
             'denominator': 'archived replies only; missing responses and skipped sends are not individual window rows',
             'slo_ms': TARGETS, 'time_comparison_tolerance_ms': TOL_MS, 'runs': []}
    for scenario, policy, cohort, reference, seed in specs():
        run = f'{scenario}__{policy}'
        if reference not in refs:
            with (out / reference).open(encoding='utf-8-sig', newline='') as stream:
                refs[reference] = {r['run']: (i, r) for i, r in enumerate(csv.DictReader(stream), 2)}
        line, ref = refs[reference][run]
        if run not in cached:
            records, archive = parse_archive(root, run)
            cached[run] = archive, (reduce_archive(records) if records is not None else None)
            del records
        archive, data = cached[run]
        if not (cohort == 'primary' and policy == 'proposed'):
            del cached[run]
        changes = mismatch(data[-1], ref) if data is not None else {}
        matched = data is not None and not changes
        source = 'raw_reconciled' if matched else ('summary_only_raw_mismatch' if changes else 'summary_only_raw_missing')
        base = dict(scenario=scenario[:2], engine='MySQL' if cohort == 'mysql' else 'PostgreSQL',
                    cohort=cohort, policy=policy, run=run, seed=seed, evidence=source)
        entry = {**base, 'reference_path': f'results/{reference}', 'reference_line': line,
                 'raw_archive': archive, 'differences_raw_vs_reference': changes}
        if matched:
            attack, legal, census, clocks, _ = data
            entry.update(timing_census=census, clock_checks=clocks)
            statuses = Counter(r['status'] for rs in attack.values() for r in rs)
            a = {'archived_replies': int(ref['n_atk']), **{k: len(attack[k]) for k in BUCKETS}}
            a.update(timeout_status=statuses['timeout'], error_status=statuses['error'],
                     post_dispatch_timeout=sum(r['status'] == 'timeout' for r in attack[BUCKETS[2]]),
                     post_dispatch_failure=sum(r['status'] != 'timeout' for r in attack[BUCKETS[2]]),
                     unresolved_timeout=sum(r['status'] == 'timeout' for r in attack[BUCKETS[4]]))
            if sum(a[k] for k in BUCKETS) != a['archived_replies']:
                raise AssertionError(f'unbalanced attack accounting: {run}')
            span = archive['meta']['duration'] - archive['meta']['warmup']
            timed_groups = [(k, attack[k]) for k in BUCKETS] + [
                ('dispatched_or_completed', attack[BUCKETS[2]] + attack[BUCKETS[3]])]
            for bucket, group in timed_groups:
                stats = db_stats(group)
                seconds = stats['db_observed_seconds']
                db_output.append({**base, 'outcome': bucket, 'archived_replies': len(group), **stats,
                                  'db_observed_s_per_window_s': seconds / span if seconds is not None else None})
            for cls, target in TARGETS.items():
                legal_output.append({**base, 'class': cls, 'slo_ms': target, **legal_metrics(legal[cls], target)})
        else:
            n, ok, rejected, timeout = (int(ref[k]) for k in ('n_atk', 'atk_ok', 'atk_rej', 'atk_to'))
            # Without matching per-request rows no failure/timeout can be placed by phase.
            leftovers = n - ok - rejected
            a = {'archived_replies': n, 'rejected': rejected,
                 'undispatched_queue_timeout': None, 'post_dispatch_timeout_failure': None,
                 'completed_db_work': ok, 'unresolved': leftovers,
                 'timeout_status': timeout, 'error_status': None, 'post_dispatch_timeout': None,
                 'post_dispatch_failure': None, 'unresolved_timeout': timeout}
            for bucket in BUCKETS + ('dispatched_or_completed',):
                db_output.append({**base, 'outcome': bucket, 'archived_replies': a.get(bucket)})
            for cls, target in TARGETS.items():
                pre = 'cheap' if cls == 'OLTP' else 'costly'
                n = int(ref[f'n_{pre}'])
                frac = float(ref[f'{pre}_SQR']) if n else None
                completed = round(n * frac) if n else 0
                legal_output.append({**base, 'class': cls, 'slo_ms': target, 'archived_replies': n,
                                     'completed': completed, 'final_completion_rate': frac,
                                     'success_p99_ms': float(ref[f'{pre}_P99']) if completed else None})
        index['runs'].append(entry)
        attack_output.append({**base, **a, 'paper_style_dr': float(ref['DR'])})
        if not matched and float(ref['atk_db_seconds']) > 0:
            # Legacy aggregator zero-filled missing timings; positive statistic only,
            # not proof of full coverage or a recomputed per-request total.
            entry['historical_success_db_observed_s_per_window_s'] = float(ref['atk_db_seconds'])
        if matched:
            del attack, legal
        del data
    dump_csv(out / 'evidence_archive_attack.csv', attack_output)
    dump_csv(out / 'evidence_archive_legit.csv', legal_output)
    dump_csv(out / 'evidence_archive_db.csv', db_output)
    (out / 'evidence_archive_index.json').write_text(json.dumps(index, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    print('Wrote evidence_archive_*:', dict(Counter(r['evidence'] for r in attack_output)))


if __name__ == '__main__':
    main()
