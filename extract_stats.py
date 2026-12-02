"""
Extract statistics from key scenarios with n=3 repetitions
"""
import pandas as pd
import numpy as np
from scipy import stats

df = pd.read_csv('results/summary.csv')

# Key scenarios with their s-tagged repetitions
key_scenarios = {
    'E4_lowcost': ['E4_lowcost__proposed_s100', 'E4_lowcost__proposed_s200', 'E4_lowcost__proposed_s300'],
    'E5_highcost': ['E5_highcost__proposed_s100', 'E5_highcost__proposed_s200', 'E5_highcost__proposed_s300'],
    'E6_slow': ['E6_slow__proposed_s100', 'E6_slow__proposed_s200', 'E6_slow__proposed_s300'],
    'E7_repeat': ['E7_repeat__proposed_s100', 'E7_repeat__proposed_s200', 'E7_repeat__proposed_s300'],
    'E10_adaptive': ['E10_adaptive__proposed_s100', 'E10_adaptive__proposed_s200', 'E10_adaptive__proposed_s300'],
}

metrics = ['DR', 'FPR', 'SQR', 'P99', 'cheap_SQR', 'costly_SQR', 'active_DR']

print("=" * 100)
print("KEY SCENARIOS WITH n=3 REPETITIONS (different seeds)")
print("=" * 100)

results_summary = {}

for scenario_name, run_names in key_scenarios.items():
    print(f"\n{scenario_name}:")
    print("-" * 80)
    
    # Filter data for these runs
    runs_data = df[df['run'].isin(run_names)]
    
    if len(runs_data) == 0:
        print(f"  ⚠️  No data found for {scenario_name}")
        continue
    
    if len(runs_data) < 3:
        print(f"  ⚠️  Only {len(runs_data)}/3 repetitions found")
    
    results_summary[scenario_name] = {}
    
    for metric in metrics:
        if metric not in runs_data.columns:
            continue
        
        values = pd.to_numeric(runs_data[metric], errors='coerce').dropna()
        
        if len(values) > 0:
            mean_val = values.mean()
            std_val = values.std()
            
            # Calculate 95% CI using t-distribution
            if len(values) > 1:
                ci = stats.t.interval(0.95, len(values)-1, loc=mean_val, scale=std_val/np.sqrt(len(values)))
                ci_margin = ci[1] - mean_val
            else:
                ci_margin = 0
            
            results_summary[scenario_name][metric] = {
                'mean': mean_val,
                'std': std_val,
                'ci_margin': ci_margin,
                'n': len(values)
            }
            
            # Format output
            if ci_margin > 0:
                print(f"  {metric:15} {mean_val:.4f} ± {ci_margin:.4f}  (n={len(values)}, std={std_val:.4f})")
            else:
                print(f"  {metric:15} {mean_val:.4f}           (n={len(values)}, std={std_val:.4f})")
        else:
            print(f"  {metric:15} NO DATA")

print("\n" + "=" * 100)
print("TABLE FORMAT FOR PAPER (95% CI)")
print("=" * 100)

# Generate LaTeX table rows
print("\nScenario & Configuration & DR & FPR & SQR & P99(ms) & Expensive SQR \\\\")
for scenario_name in key_scenarios.keys():
    if scenario_name in results_summary:
        r = results_summary[scenario_name]
        
        dr = f"{r['DR']['mean']:.2f}±{r['DR']['ci_margin']:.2f}" if 'DR' in r else "N/A"
        fpr = f"{r['FPR']['mean']:.3f}±{r['FPR']['ci_margin']:.3f}" if 'FPR' in r else "N/A"
        sqr = f"{r['SQR']['mean']:.3f}±{r['SQR']['ci_margin']:.3f}" if 'SQR' in r else "N/A"
        p99 = f"{r['P99']['mean']:.1f}±{r['P99']['ci_margin']:.1f}" if 'P99' in r else "N/A"
        costly_sqr = f"{r['costly_SQR']['mean']:.3f}±{r['costly_SQR']['ci_margin']:.3f}" if 'costly_SQR' in r else "N/A"
        
        print(f"{scenario_name.replace('_', ' ')} & proposed & {dr} & {fpr} & {sqr} & {p99} & {costly_sqr} \\\\")

print("\n" + "=" * 100)
