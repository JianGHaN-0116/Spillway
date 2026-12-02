"""Independently reconcile held-out benign TCP trials and calculate paired effects."""
import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median, mean

from e2e_admission_audit import audit


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_csv(path, records):
    with path.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)


def pct(a, b):
    return 100 * a / b if b else None


def qstage(x, k):
    values = []
    for r in x:
        if r['enqueued'] is not None:
            end = r['dispatched'] if r['dispatched'] is not None else r['response_queued']
            values.append(1000 * (end - r['enqueued']))
    return median(values) if values else None


CONTRASTS = {
    'gate_given_isolation': (('full', 1), ('no_gates', -1)),
    'gate_without_isolation': (('no_isolation', 1), ('neither', -1)),
    'isolation_given_gate': (('full', 1), ('no_isolation', -1)),
    'isolation_without_gate': (('no_gates', 1), ('neither', -1)),
    'interaction': (('full', 1), ('no_gates', -1), ('no_isolation', -1), ('neither', 1)),
    'trust_discount': (('full', 1), ('no_discount', -1)),
    'aa_vs_base': (('bouncer_aa', 1), ('bouncer', -1)),
    'htu_vs_base': (('bouncer_htu', 1), ('bouncer', -1)),
}


def summarize(root):
    manifest, groups, frozen = [read(root / x) for x in
                               ('manifest.json', 'heldout_groups.json', 'frozen_online.json')]
    groups = [g for g in groups if g['valid']]
    expected = {(s, seed) for s in ('steady', 'burst') for seed in manifest['holdout_seeds']}
    if len(groups) != len(expected) or {(g['workload'],g['seed']) for g in groups} != expected:
        raise ValueError('incomplete/duplicate paired groups')
    rows, effects, totals, traffic = [], [], Counter(), defaultdict(Counter)
    for g in groups:
        work, seed = g['workload'], g['seed']
        folder = root / 'heldout' / f'{work}-{seed}'
        plan_path, ref = folder / 'plan.json', folder / 'reference.json'
        plan = read(plan_path)
        online = read(ref)['online']
        if (online['spillway'] != frozen['spillway'] or online['seed'] != seed
                or any(online['bouncer'][k] != v for k, v in frozen['base'].items())
                or any(online['bouncer']['fairness_' + m] != frozen[m] for m in ('aa', 'htu'))
                or sorted(g['order']) != sorted(manifest['policies'])):
            raise ValueError(f'frozen settings/group mismatch: {folder}')
        raw = {}
        for policy in g['order']:
            f = folder / f"{g['attempt']}-{policy}"
            cf,c,x,saved = [read(f/name) for name in ('config.json','client.json','proxy.json','audit.json')]
            r = audit(plan,c['requests'],x['requests'])
            if (cf['plan_sha256'] != sha(plan_path) or cf['reference_sha256'] != sha(ref)
                    or cf['policy'] != policy or not r['valid'] or not saved['valid'] or c['errors']
                    or r['categories'] != saved['categories'] or x['max_running'] > manifest['slots']):
                raise ValueError(f'raw log check failed: {f}')
            totals.update(planned=len(plan), send_deviations=r['schedule']['violations'],
                          **r['categories']['all']['status_counts'])
            traffic[work,policy].update(x['gate_triggers'])
            by_id = {p['id']: p['analytical'] for p in plan}
            for cls, key in [('oltp','transactional'),('olap','analytical')]:
                m = r['categories'][key]
                p = [v for v in x['requests'] if by_id[v['id']] == (cls == 'olap')]
                bands = Counter(v['band'] for v in p)
                statuses = m['status_counts']
                row = dict(workload=work, seed=seed, policy=policy, cls=cls, planned=m['planned'],
                           sent=m['sent'], final_pct=pct(m['success'],m['planned']),
                           timely_pct=pct(m['within_target'],m['planned']),
                           success_p99_ms=1000*m['success_p99'] if m['success_p99'] is not None else None,
                           queue_median_ms=qstage(p,key), band_H=bands['H'], band_M=bands['M'], band_L=bands['L'],
                           rejected=statuses['rejected'], queue_timeout=statuses['queue_timeout'],
                           shadow_rejections=sum(bool(v.get('shadow_rejection')) for v in p),
                           fairness_overrides=sum(v.get('prediction',{}).get('override',False) for v in p),
                           rejected_identity=sum(v['gate']=='identity_bucket' for v in p),
                           rejected_feedback=sum(v['gate']=='low_feedback' for v in p),
                           rejected_queue_depth=sum((v['gate'] or '').startswith('queue_depth') for v in p))
                rows.append(row)
                raw[cls,policy]=row
        for cls in ('oltp','olap'):
            for name, terms in CONTRASTS.items():
                record = dict(workload=work,seed=seed,cls=cls,contrast=name)
                for metric in ('final_pct','timely_pct','success_p99_ms','queue_median_ms'):
                    xs = [raw[cls,k][metric] for k,_ in terms]
                    record[metric+'_delta'] = sum(v*w for v,(_,w) in zip(xs,terms)) if all(v is not None for v in xs) else None
                effects.append(record)
    panels = defaultdict(list)
    for r in rows:
        panels[(r['workload'],r['policy'],r['cls'])].append(r)
    by_cell = {}
    for (w,p,c),xs in panels.items():
        item = {}
        for metric in ('timely_pct','final_pct','queue_median_ms','success_p99_ms'):
            vs = [r[metric] for r in xs if r[metric] is not None]
            item[metric] = dict(mean=mean(vs),minimum=min(vs),maximum=max(vs)) if vs else None
        item['rows'] = xs
        by_cell.setdefault(w,{}).setdefault(p,{})[c] = item
    result = dict(heldout_trials=len(groups)*len(manifest['policies']), groups=len(groups), totals=totals,
                  cells=by_cell, gate_counts={f'{w}/{p}':n for (w,p),n in traffic.items()})
    write_csv(root/'paired_service.csv',rows)
    write_csv(root/'paired_effects.csv',effects)
    (root/'summary.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    args = parser.parse_args()
    result = summarize(args.archive)
    print(result['totals'])
    for w, policies in result['cells'].items():
        for p, classes in policies.items():
            print(w,p,*(round(classes[c]['timely_pct']['mean'],2) for c in ('oltp','olap')))
