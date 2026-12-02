#!/usr/bin/env python3
import pandas as pd
import sys

df = pd.read_csv(sys.argv[1])
e14 = df[df['run'].str.startswith('E14_low_slow')].copy()
e14['config'] = e14['run'].str.extract(r'__(.*?)_u\d+')[0]
e14['n_identities'] = e14['run'].str.extract(r'_u(\d+)_')[0].astype(int)
e14['rate_per_id'] = e14['run'].str.extract(r'_r(\d+)')[0].astype(int)

# proposed_full配置分析
proposed = e14[e14['config'] == 'proposed_full']
print('【E14 proposed_full配置分析】')
print('='*80)
for n_id in sorted(proposed['n_identities'].unique()):
    data = proposed[proposed['n_identities'] == n_id].sort_values('rate_per_id')
    print(f'\nN={n_id}:')
    for _, row in data.iterrows():
        agg = row["n_identities"]*row["rate_per_id"]
        print(f'  r={row["rate_per_id"]}, agg={agg}: SQR={row["SQR"]:.3f}, cheap_SQR={row["cheap_SQR"]:.3f}, DR={row["DR"]:.3f}')

# 找到边界
good = proposed[proposed['SQR'] >= 0.90]
acceptable = proposed[proposed['SQR'] >= 0.80]

print('\n【边界总结】')
print('='*80)
if len(good) > 0:
    max_good_n = good['n_identities'].max()
    good_n_data = good[good['n_identities'] == max_good_n]
    print(f'高置信度(SQR≥0.90): N≤{max_good_n}, r≤{good_n_data["rate_per_id"].max()}')
if len(acceptable) > 0:
    max_acc_n = acceptable['n_identities'].max()
    acc_n_data = acceptable[acceptable['n_identities'] == max_acc_n]
    print(f'可接受(SQR≥0.80): N≤{max_acc_n}, r≤{acc_n_data["rate_per_id"].max()}')

# 失效模式
failures = proposed[proposed['SQR'] < 0.80]
print(f'\n【失效模式】({len(failures)}个配置点)')
for _, row in failures.iterrows():
    print(f'  N={row["n_identities"]}, r={row["rate_per_id"]}: SQR={row["SQR"]:.3f}, cheap_SQR={row["cheap_SQR"]:.3f}')
