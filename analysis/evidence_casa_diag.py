"""Offline benign pressure archive analysis. Run: python -B analysis/evidence_casa_diag.py."""
import bisect
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parent.parent
ROUNDS = {
    'original': ('e2e_pressure_20261124', ('fifo', 'casa'),
                 'results/e2e_pressure_20261124/source_snapshot/e2e_pressure_proxy.py'),
    'sensitivity': ('e2e_pressure_sensitivity_20261124', ('fifo', 'casa', 'casa16'),
                    'analysis/e2e_pressure_proxy.py'),
}


def load(p):
    return json.loads(p.read_text(encoding='utf-8'))


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def p95(xs):
    return sorted(xs)[(95 * len(xs) + 99) // 100 - 1] if xs else None


def analyze(plan, proxy, config, budget):
    logs = proxy['requests']  # arrival order: one proxy session/connection
    meta = {x['id']: x for x in plan}
    assert meta.keys() == {r['id'] for r in logs}
    assert len(logs) == len(meta)
    assert all(a['enqueued'] <= b['enqueued'] for a, b in zip(logs, logs[1:]))
    cap, wait = config['slots'], config['queue_seconds']
    aggs = [meta[r['id']]['analytical'] for r in logs]
    events = defaultdict(list)
    enqueue = [r['enqueued'] for r in logs]
    dispatch = sorted(r['dispatched'] for r in logs if r['dispatched'] is not None)
    pe = proxy['policy_events']
    update_start = [e['at'] for e in pe]
    update_end = []
    for j, at in enumerate(update_start):
        # at logs the dispatch loop's initial sample, not the instant of update.
        # Must apply by the next pick/dispatch, input coroutine, or next logged turn.
        choices = [xs[k] for xs in (enqueue, dispatch, update_start)
                   if (k := bisect.bisect_right(xs, at)) < len(xs)]
        assert choices
        update_end.append(min(choices))
        events[at]
        events[update_end[-1]]
    assert all(x <= y for x, y in zip(update_end, update_end[1:]))
    levels = [0] + [e['next'] for e in pe]
    assert levels[:-1] == [e['previous'] for e in pe]

    def level_bounds(t):
        poss = levels[bisect.bisect_right(update_end, t):bisect.bisect_right(update_start, t) + 1]
        return min(poss), max(poss)

    weight = [r.get('slot_weight', 1) for r in logs]
    peak_upper = int(proxy['max_running'])
    peak_virtual = int(proxy['max_weighted_slots'] if budget else peak_upper)
    if budget:
        assert max(r['occupied_slots_after_pick'] for r in logs if r['dispatched'] is not None) == peak_virtual
    for i, r in enumerate(logs):
        start, dq, response = r['enqueued'], r['dispatched'], r['response_queued']
        assert start is not None and response is not None
        assert r['received'] <= r['decided'] <= start <= response <= r['responded']
        if dq is None:
            assert r['status'] == 'queue_timeout' and r['db_started'] is None and r['db_returned'] is None
            lo, hi = start + wait, response
        else:
            assert start <= dq <= r['db_started'] <= r['db_returned'] <= response
            assert r['status'] in ('ok', 'statement_timeout', 'other_error')
            if budget:
                lvl_lo, lvl_hi = level_bounds(dq)
                if aggs[i]:
                    assert weight[i] == 2 + lvl_lo == 2 + lvl_hi
                else:
                    assert weight[i] == 1
            lo = hi = dq
            events[dq].extend([('con_l', i, 1), ('con_u', i, 1)])
            events[r['db_started']].append(('pg', i, 1))
            events[r['db_returned']].extend([('con_l', i, -1), ('pg', i, -1)])
            events[response].append(('con_u', i, -1))
        assert start <= lo <= hi
        events[start].extend([('q_l', i, 1), ('q_u', i, 1)])
        events[lo].append(('q_l', i, -1))
        events[hi].append(('q_u', i, -1))

    times = sorted(events)
    first, last = times[0], times[-1]
    total = last - first
    q = {'q_l': set(), 'q_u': set()}
    point_waiting = 0
    con = defaultdict(int)
    virt = defaultdict(int)
    dur = defaultdict(float)
    active = {}
    longest = defaultdict(float)
    longest_witness = None
    witness_at = 0.0
    peak_q = 0
    peak_q_lower = 0
    observed_peak_lo = 0
    observed_peak_hi = 0
    observed_peak_virt_lo = 0
    observed_peak_virt_hi = 0
    dispatch_checks = 0
    area = defaultdict(float)
    for t, nxt in zip(times, times[1:] + [last]):
        for typ, i, delta in events[t]:
            if typ in q:
                (q[typ].add if delta > 0 else q[typ].remove)(i)
                if typ == 'q_l' and not aggs[i]:
                    point_waiting += delta
            elif typ != 'pg':
                con[typ] += delta
                virt[typ] += delta * weight[i]
            else:
                con['pg'] += delta
        for typ, i, delta in events[t]:
            if budget and typ == 'con_l' and delta == 1:
                assert virt['con_l'] <= logs[i]['occupied_slots_after_pick'] <= virt['con_u']
                dispatch_checks += 1
        if nxt == t:
            continue
        dt = nxt - t
        ql, qu = len(q['q_l']), len(q['q_u'])
        pl, pu = con['con_l'], min(cap, con['con_u'])
        vl, vu = virt['con_l'], min(budget or cap, virt['con_u'])
        if budget:
            # All running jobs have positive weight; no extra slot can fit at budget.
            pu = min(pu, pl + budget - vl)
        assert 0 <= con['pg'] <= pl <= pu <= cap
        assert 0 <= vl <= vu <= (budget or cap) and ql <= qu
        peak_q, peak_q_lower = max(qu, peak_q), max(ql, peak_q_lower)
        observed_peak_lo, observed_peak_hi = max(pl, observed_peak_lo), max(pu, observed_peak_hi)
        observed_peak_virt_lo, observed_peak_virt_hi = max(vl, observed_peak_virt_lo), max(vu, observed_peak_virt_hi)
        for k, v in [('queue_lb', ql), ('queue_ub', qu), ('conn_lb', pl), ('conn_ub', pu),
                     ('virtual_lb', vl), ('virtual_ub', vu), ('libpq_active', con['pg']),
                     ('point_wait_lb', point_waiting)]:
            area[k] += dt * v
        head = min(q['q_u']) if qu else None
        has_head = head in q['q_l']
        level_l, level_u = level_bounds(t)
        hw = 2 + level_l if has_head and aggs[head] else 1
        queued_idle = ql > 0 and pu < cap
        blocked = bool(budget and queued_idle and (
            vl == budget or (has_head and vl + hw > budget)))
        # If enough budget remains even at the upper occupancy bound for a later
        # queued request, this is fit-behind-head, not just an exhausted budget.
        follower = None
        if blocked and has_head and vu < budget and point_waiting:
            follower = min((i for i in q['q_l'] if i > head and not aggs[i]), default=None)
        hol = follower is not None
        for k, cond in [('queue_lb', ql > 0), ('queue_ub', qu > 0),
                        ('queue_10_lb', ql >= 10), ('queue_10_ub', qu >= 10),
                        ('queued_idle_lb', queued_idle), ('queued_full_lb', ql > 0 and pl == cap),
                        ('budget_block_lb', blocked), ('hol_fit_lb', hol),
                        ('budget_exhausted_lb', blocked and vl == budget),
                        ('budget_block_min_weight_lb', bool(budget and queued_idle and (
                            vl == budget or (has_head and vl + (2 if aggs[head] else 1) > budget))))]:
            if cond:
                if k not in active:
                    active[k] = t
                dur[k] += dt
                longest[k] = max(longest[k], nxt - active[k])
            else:
                active.pop(k, None)
        if blocked:
            area['point_wait_budget_lb'] += dt * point_waiting
        if hol:
            area['point_wait_hol_lb'] += dt * point_waiting
            if dt > witness_at:
                witness_at = dt
                longest_witness = {'start_ms_after_first_enqueue': round(1000 * (t - first), 6),
                                   'duration_ms': round(1000 * dt, 6), 'head': logs[head]['id'],
                                   'fitting_point': logs[follower]['id'],
                                   'physical_occupied_lb': pl, 'physical_occupied_ub': pu,
                                   'virtual_occupied_lb': vl, 'virtual_occupied_ub': vu,
                                   'virtual_budget': budget, 'head_aggregate_cost_lb': hw,
                                   'feedback_level_lb': level_l, 'feedback_level_ub': level_u,
                                   'queue_depth_lb': ql, 'queue_depth_ub': qu}

    assert observed_peak_lo <= peak_upper <= observed_peak_hi
    assert observed_peak_virt_lo <= peak_virtual <= observed_peak_virt_hi
    rows = {'requests': len(logs), 'queue_timeouts': sum(r['status'] == 'queue_timeout' for r in logs),
            'window_ms': total * 1e3, 'physical_slots': cap, 'virtual_budget': budget,
            'physical_peak_logged': peak_upper, 'virtual_peak_logged': peak_virtual if budget else None,
            'peak_queue_lb': peak_q_lower, 'peak_queue_ub': peak_q,
            'point_dispatched_queue_p95_ms': p95([1e3 * (r['dispatched'] - r['enqueued'])
                      for r, agg in zip(logs, aggs) if not agg and r['dispatched'] is not None]),
            'aggregate_dispatched_queue_p95_ms': p95([1e3 * (r['dispatched'] - r['enqueued'])
                      for r, agg in zip(logs, aggs) if agg and r['dispatched'] is not None]),
            'feedback_updates': len(pe), 'feedback_max_level': max(levels),
            'feedback_uncertainty_total_ms': 1e3 * sum(y - x for x, y in zip(update_start, update_end)),
            'weighted_dispatches_checked': dispatch_checks}
    for k in ('queue_lb', 'queue_ub', 'queue_10_lb', 'queue_10_ub', 'queued_idle_lb', 'queued_full_lb',
              'budget_block_lb', 'budget_exhausted_lb', 'hol_fit_lb', 'budget_block_min_weight_lb'):
        rows[k + '_ms'] = dur[k] * 1000
        rows[k + '_longest_ms'] = longest[k] * 1000
    for k in ('conn_lb', 'conn_ub', 'virtual_lb', 'virtual_ub', 'libpq_active', 'queue_lb', 'queue_ub'):
        rows[k + '_time_mean'] = area[k] / total if budget or not k.startswith('virtual') else None
    for k in ('point_wait_lb', 'point_wait_budget_lb', 'point_wait_hol_lb'):
        rows[k + '_request_ms'] = area[k] * 1000
    for agg, cls in [(False, 'point'), (True, 'aggregate')]:
        for w in range(1, 5):
            rows[f'{cls}_dispatch_w{w}'] = (sum(a == agg and r['dispatched'] is not None and v == w
                                                   for r, a, v in zip(logs, aggs, weight)) if budget else None)
    return rows, longest_witness


def main():
    rows, witnesses, plan_digests, verified_hashes = [], [], {}, {}
    for round_name, (dir_name, policies, adapter) in ROUNDS.items():
        folder = ROOT / 'results' / dir_name
        manifest = load(folder / 'manifest.json')
        verified_hashes[round_name] = {}
        for rel, key in [('analysis/e2e_admission_proxy.py', 'analysis\\e2e_admission_proxy.py'),
                         (adapter, 'analysis\\e2e_pressure_proxy.py')]:
            digest = sha(ROOT / rel)
            assert digest == manifest['source_sha256'][key], (round_name, rel)
            verified_hashes[round_name][rel] = digest
        valid = [g for g in load(folder / 'groups.json') if g['valid']]
        paired = list(csv.DictReader((folder / 'paired.csv').open(newline='', encoding='utf-8')))
        assert len({(g['scenario'], g['seed']) for g in valid}) == len(valid)
        for group in sorted(valid, key=lambda g: (g['scenario'] != 'control', g['scenario'], g['seed'])):
            scenario, seed, attempt = (group[k] for k in ('scenario', 'seed', 'attempt'))
            group_dir = folder / f'{scenario}-{seed}'
            plan_path = group_dir / 'plan.json'
            digest = sha(plan_path)
            plan = load(plan_path)
            key = (scenario, seed)
            if key in plan_digests:
                assert digest == plan_digests[key]
            plan_digests[key] = digest
            assert all(r['cohort'] == 'ordinary' for r in plan) == (scenario == 'control')
            matched = {(r['policy'], r['cls']): r for r in paired if r['scenario'] == scenario
                       and int(r['seed']) == seed and r['cohort'] == 'ordinary'}
            for policy in policies:
                run = group_dir / f'{attempt}-{policy}'
                audit, config, proxy = [load(run / f'{kind}.json') for kind in ('audit', 'config', 'proxy')]
                assert audit['valid'] and audit['reconciled'] and config['policy'] == policy
                assert config['plan_sha256'] == digest and config['slots'] == manifest['slots']
                budget = manifest['policy_settings'][policy].get('virtual_budget', config['slots']) if policy != 'fifo' else None
                result, witness = analyze(plan, proxy, config, budget)
                base = dict(round=round_name, scenario=scenario, no_added=scenario == 'control', seed=seed,
                            policy=policy, run_order=group['order'].index(policy) + 1,
                            archive=str(run.relative_to(ROOT).as_posix()), plan_sha256=digest)
                for source_cls, label in [('oltp', 'point'), ('olap', 'aggregate')]:
                    match = matched[(policy, source_cls)]
                    base[f'ordinary_{label}_on_time_pct'] = float(match['on_time_pct'])
                    base[f'ordinary_{label}_vs_fifo_pp'] = float(match['delta_vs_fifo_pp'])
                rows.append(base | result)
                if witness:
                    witnesses.append({k: base[k] for k in ('round', 'scenario', 'seed', 'policy', 'archive')} | witness)
    out = ROOT / 'results'
    with (out / 'evidence_casa_diag.csv').open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows({k: round(v, 6) if isinstance(v, float) else v for k, v in row.items()} for row in rows)
    (out / 'evidence_casa_witnesses.json').write_text(json.dumps(
        {'source_hashes': verified_hashes, 'longest_elementary_hol_witness_by_run': witnesses},
        indent=2) + '\n', encoding='utf-8')
    print(f'{len(rows)} valid archived runs; {len(witnesses)} fit-behind-head witnesses')


if __name__ == '__main__':
    main()
