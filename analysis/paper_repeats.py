#!/usr/bin/env python3
"""Reaggregate the archived core-policy repeats used in the paper."""
import csv
import json
from pathlib import Path

from aggregate import analyze, RAW, OUT


def main():
    rows = []
    for scenario in ('E4_lowcost', 'E5_highcost', 'E6_slow', 'E7_repeat', 'E10_adaptive'):
        for seed in (100, 200, 300):
            run = f'{scenario}__proposed_s{seed}'
            raw = Path(RAW)
            meta = json.loads((raw / f'{run}.meta.json').read_text())
            if (meta['warmup'], meta['duration']) != (30, 90):
                raise ValueError(f'Unexpected window for {run}: {meta}')
            for shard in range(3):
                with (raw / f'{run}.c{shard}.jsonl').open() as stream:
                    if json.loads(stream.readline())['meta']['tag'] != run:
                        raise ValueError(f'Unexpected shard tag for {run}, shard {shard}')
            metrics = analyze(run)
            if not metrics or any(metrics[k] <= 0 for k in ('n_legit', 'n_atk', 'n_costly')):
                raise ValueError(f'Incomplete measurement for {run}')
            rows.append({'seed': seed, **metrics})
    with (Path(OUT) / 'paper_repeats.csv').open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


if __name__ == '__main__':
    main()
