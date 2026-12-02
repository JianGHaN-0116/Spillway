"""Audit archived E10 scores with a fixed state per observed response.

Run with `python analysis/evidence_trust_archive.py`. Standard library only.
Reads local archive files and writes one aggregate JSON. No traffic or server code.
"""

from collections import Counter
from csv import DictReader
from hashlib import sha256
import json
from pathlib import Path
from statistics import fmean, quantiles

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / 'results' / 'raw'
OUTPUT = ROOT / 'results' / 'evidence_trust_archive.json'
METHODS = {
    'proposed': {'discount': 0.5, 'pressure_thresholds': False, 'revision': False},
    'proposed_full': {'discount': 0.5, 'pressure_thresholds': True, 'revision': True},
    'wo_trust_discount': {'discount': 0.0, 'pressure_thresholds': False, 'revision': True},
}
COHORTS = (('oltp', 0), ('olap', 0), ('attack', 1))
ROUND_ERROR = 0.00005 + 1e-12  # four decimal places, with a float margin
SCORE_FIELDS = ('risk', 'anom', 'beh', 'sys', 'trust', 'braw', 'pressure')
BANDS = ('H', 'M', 'L')


def clip(value):
    return min(1.0, max(0.0, value))


def bounds(value):
    return clip(value - ROUND_ERROR), clip(value + ROUND_ERROR)


def score(anomaly, behavior, system, trust, discount):
    return clip(0.45 * anomaly * (1.0 - discount * trust)
                + 0.40 * behavior + 0.15 * system)


def thresholds(pressure, pressure_enabled):
    if not pressure_enabled:
        return 0.35, 0.65
    low = max(0.05, 0.35 - 0.18 * pressure)
    return low, max(low + 0.05, 0.65 - 0.20 * pressure)


def possible_bands(risk, pressure, pressure_enabled):
    # Both thresholds decrease monotonically with pressure on [0, 1].
    low_min, high_min = thresholds(pressure[1], pressure_enabled)
    low_max, high_max = thresholds(pressure[0], pressure_enabled)
    return ''.join(band for band, possible in zip(BANDS, (
        risk[0] < low_max, risk[1] >= low_min and risk[0] < high_max,
        risk[1] >= high_min,
    )) if possible)


def describe(values):
    if not values:
        return None
    p05, *_, p95 = quantiles(values, n=20, method='inclusive') if len(values) > 1 else [values[0]] * 19
    return {key: round(value, 8) for key, value in {
        'min': min(values), 'p05': p05, 'mean': fmean(values),
        'p95': p95, 'max': max(values),
    }.items()}


def analyze_rows(rows, native_discount, pressure_enabled):
    status, paths, missing, bands_on, bands_off, transitions, route = (Counter() for _ in range(7))
    risks = {key: [] for key in ('on', 'off', 'off_minus_on', 'scorer_trust', 'logged_raw_trust',
                                 'native_score_abs_error', 'behavior_abs_error')}
    score_incompatible = behavior_incompatible = raw_trust_behavior_incompatible = 0
    for row in rows:
        status[row.get('status', '<missing>')] += 1
        paths[row.get('rej') or '(none)'] += 1
        bad = [field for field in SCORE_FIELDS if not isinstance(row.get(field), (int, float))
               or not 0.0 <= row[field] <= 1.0]
        if bad:
            missing.update(bad)
            continue
        a, b, s, logged_trust, raw = (row[field] for field in ('anom', 'beh', 'sys', 'trust', 'braw'))
        a_lo, a_hi = bounds(a)
        b_lo, b_hi = bounds(b)
        s_lo, s_hi = bounds(s)
        logged_lo, logged_hi = bounds(logged_trust)
        # UserWindow.features blends raw trust (the logged allowance input)
        # with stable trust, which remains at its 0.5 prior in both methods.
        t = 0.7 * logged_trust + 0.15
        t_lo, t_hi = 0.7 * logged_lo + 0.15, 0.7 * logged_hi + 0.15
        r_lo, r_hi = bounds(row['risk'])
        native_lo = score(a_lo, b_lo, s_lo, t_hi, native_discount)
        native_hi = score(a_hi, b_hi, s_hi, t_lo, native_discount)
        native = max(native_lo, r_lo), min(native_hi, r_hi)
        risks['native_score_abs_error'].append(abs(score(a, b, s, t, native_discount) - row['risk']))
        raw_lo, raw_hi = bounds(raw)
        risks['behavior_abs_error'].append(abs(clip(0.7 * raw + 0.3 * (1 - t)) - b))
        if clip(0.7 * raw_lo + 0.3 * (1 - t_hi)) > b_hi or clip(0.7 * raw_hi + 0.3 * (1 - t_lo)) < b_lo:
            behavior_incompatible += 1
        if (clip(0.7 * raw_lo + 0.3 * (1 - logged_hi)) > b_hi
                or clip(0.7 * raw_hi + 0.3 * (1 - logged_lo)) < b_lo):
            raw_trust_behavior_incompatible += 1
        if native[0] > native[1]:
            score_incompatible += 1
            continue

        # Under the configured weights and normalized components the sum is
        # already in [0,1], so clipping never changes the discount difference.
        delta_lo, delta_hi = 0.225 * a_lo * t_lo, 0.225 * a_hi * t_hi
        if native_discount:
            interval_on = native
            interval_off = (clip(native[0] + delta_lo), clip(native[1] + delta_hi))
        else:
            interval_off = native
            interval_on = (clip(native[0] - delta_hi), clip(native[1] - delta_lo))
        pressure = bounds(row['pressure'])
        on = possible_bands(interval_on, pressure, pressure_enabled)
        off = possible_bands(interval_off, pressure, pressure_enabled)
        bands_on[on] += 1
        bands_off[off] += 1
        transitions[f'{on}->{off}'] += 1
        risks['on'].append(score(a, b, s, t, 0.5))
        risks['off'].append(score(a, b, s, t, 0.0))
        risks['off_minus_on'].append(0.225 * a * t)
        risks['scorer_trust'].append(t)
        risks['logged_raw_trust'].append(logged_trust)

        native_bands = on if native_discount else off
        attempted = row.get('ptry')
        rejection = row.get('rej') or ''
        # Scheduler attempts reflect the actual selected band. Admission_L in
        # full has a separate preemption path and need not reflect the score.
        if attempted in BANDS:
            route['scheduler_attempt_checked'] += 1
            if attempted not in native_bands:
                route['scheduler_attempt_incompatible'] += 1
            if rejection.startswith('depth_') and rejection != f'depth_{attempted}':
                route['depth_label_incompatible'] += 1
        elif rejection.startswith('admission_'):
            tag = rejection.removeprefix('admission_')
            if pressure_enabled and tag == 'L':
                route['admission_L_may_be_group_override'] += 1
                if 'L' not in native_bands:
                    route['admission_L_score_band_excludes_L'] += 1
            else:
                route['other_admission_label_checked'] += 1
                if tag not in native_bands:
                    route['other_admission_label_incompatible'] += 1
        else:
            route['no_attempt_or_admission_label'] += 1

    definite = {key: n for key, n in transitions.items() if len(key) == 4}
    return {
        'responses': len(rows), 'score_fields_complete': len(risks['native_score_abs_error']),
        'usable_bands': len(risks['on']), 'missing_or_invalid_fields': dict(missing),
        'score_incompatible_with_rounding': score_incompatible,
        'behavior_incompatible_with_rounding': behavior_incompatible,
        'behavior_incompatible_if_using_logged_raw_trust_directly': raw_trust_behavior_incompatible,
        'risk_and_trust_rounded_input_estimates': {key: describe(vals) for key, vals in risks.items()},
        'score_bands_discount_on': dict(bands_on), 'score_bands_discount_off': dict(bands_off),
        'on_to_off_score_band_transition_sets': dict(transitions),
        'definite_moved_to_higher_risk_band': sum(n for key, n in definite.items() if key[0] != key[-1]),
        'rounding_ambiguous': sum(transitions.values()) - sum(definite.values()),
        'observed_status': dict(status), 'observed_rejection_labels': dict(paths),
        'native_routing_crosscheck': dict(route),
        'predecision_hard_gate_reconstructable': 0,
        'counterfactual_hard_gate_changes': None,
    }


def audit_run(method, policy):
    name = f'E10_adaptive__{method}' + ('_revision' if policy['revision'] else '')
    digests = {}

    def archive_bytes(filename):
        data = (RAW / filename).read_bytes()
        digests[filename] = sha256(data).hexdigest()
        return data

    run_meta = json.loads(archive_bytes(f'{name}.meta.json'))
    proxy = json.loads(archive_bytes(f'proxy_{name}.json'))
    if proxy['method'] != method:
        raise ValueError(f'Unexpected proxy method in {name}')
    cohorts = {}
    all_fields = set()
    for index, (cohort, atk) in enumerate(COHORTS):
        header, *rows = map(json.loads, archive_bytes(f'{name}.c{index}.jsonl').splitlines())
        meta = header['meta']
        if meta['mode'] != cohort or meta['tag'] != name:
            raise ValueError(f'Unexpected cohort metadata in {name}.c{index}')
        if any(row.get('atk') != atk for row in rows):
            raise ValueError(f'Unexpected attack flag in {name}.c{index}')
        for row in rows:
            all_fields.update(row)
        cohorts[cohort] = meta, rows

    t0 = min(row['t_send'] for _, rows in cohorts.values() for row in rows)
    window_lo, window_hi = t0 + run_meta['warmup'], t0 + run_meta['duration']
    audited = {}
    for cohort, (meta, rows) in cohorts.items():
        window_rows = [row for row in rows if window_lo <= row['t_send'] <= window_hi]
        audited[cohort] = {
            'client_sent': meta['sent'], 'client_notsent': meta['notsent'],
            'sent_without_response_row': meta['sent'] - len(rows),
            'all_responses': analyze_rows(rows, policy['discount'], policy['pressure_thresholds']),
            'paper_measurement_window': analyze_rows(window_rows, policy['discount'], policy['pressure_thresholds']),
        }
    sent = sum(item['client_sent'] for item in audited.values())
    recv = sum(item['all_responses']['responses'] for item in audited.values())
    return {
        'input_sha256': digests, 'native_policy': policy,
        'proxy_totals': {key: proxy.get(key) for key in (
            'n_arrive', 'n_reject', 'n_group_reject', 'n_novelty_reject', 'n_decide_err',
            'n_rej_depth', 'n_admit', 'n_exec', 'n_timeout')},
        'client_totals': {'sent': sent, 'response_rows': recv, 'response_coverage': recv / sent},
        'paper_measurement_window': {'clock': 't_send', 'relative_to_earliest_response_send': [run_meta['warmup'], run_meta['duration']]},
        'archived_response_fields': sorted(all_fields),
        'cohorts': audited,
    }


def main():
    results = {
        'scope': 'Fixed historical scored state per response, change anomaly discount only',
        'cohorts': {'oltp': 'legitimate OLTP', 'olap': 'legitimate OLAP', 'attack': 'malicious'},
        'missing_hard_gate_state': [
            'Per-decision identity and shared bucket existence, balance, capacity, rate, refill timestamp and take time',
            'Per-decision grouped gate and global feedback gate state and outcomes by stage',
            'Exact pre-enqueue per-band and cost-class depth for a different routing branch',
        ],
        'runs': {method: audit_run(method, policy) for method, policy in METHODS.items()},
    }
    summary_path = ROOT / 'results' / 'summary_primary.csv'
    with summary_path.open(encoding='utf-8', newline='') as source:
        primary = next(row for row in DictReader(source) if row['run'] == 'E10_adaptive__proposed')
    core_olap = results['runs']['proposed']['cohorts']['olap']['paper_measurement_window']
    summary_sqr = float(primary['costly_SQR'])
    core_sqr = core_olap['observed_status'].get('ok', 0) / core_olap['responses']
    results['primary_summary_provenance_check'] = {
        'summary_file': summary_path.relative_to(ROOT).as_posix(),
        'summary_sha256': sha256(summary_path.read_bytes()).hexdigest(),
        'summary_olap_sqr': summary_sqr,
        'summary_olap_rows': int(primary['n_costly']),
        'archive_olap_sqr': core_sqr,
        'archive_olap_rows': core_olap['responses'],
        'archive_matches_summary_olap_sqr_and_count': (
            abs(summary_sqr - core_sqr) < 1e-12 and int(primary['n_costly']) == core_olap['responses']),
    }
    OUTPUT.write_text(json.dumps(results, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print('Primary summary provenance:', results['primary_summary_provenance_check'])
    for method, run in results['runs'].items():
        print(method, run['client_totals'])
        for cohort, counts in run['cohorts'].items():
            for window in ('all_responses', 'paper_measurement_window'):
                metric = counts[window]
                print(f'  {cohort} {window}: {metric["usable_bands"]}/{metric["responses"]} scored, '
                      f'mean delta={metric["risk_and_trust_rounded_input_estimates"]["off_minus_on"]["mean"]:.6f}, '
                      f'transitions={metric["on_to_off_score_band_transition_sets"]}')
    print(f'Wrote {OUTPUT.relative_to(ROOT)}')


if __name__ == '__main__':
    main()
