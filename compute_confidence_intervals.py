#!/usr/bin/env python3
"""
计算关键实验结果的置信区间
用于回应审稿意见m4
"""

import pandas as pd
import numpy as np
from scipy import stats

def compute_ci(data, confidence=0.95):
    """计算置信区间"""
    n = len(data)
    if n < 2:
        return None, None, None
    
    mean = np.mean(data)
    se = stats.sem(data)
    ci = se * stats.t.ppf((1 + confidence) / 2, n - 1)
    
    return mean, mean - ci, mean + ci

def analyze_repeats():
    """分析重复实验的结果"""
    print("分析关键实验的重复运行和置信区间\n")
    
    df = pd.read_csv('results/summary.csv')
    
    # 识别重复实验（同一场景+方法的多次运行）
    # 主要场景：E4-E8的proposed方法
    key_scenarios = [
        'E4_lowcost__proposed',
        'E5_highcost__proposed',
        'E6_slow__proposed',
        'E7_repeat__proposed',
        'E8_mixed__proposed'
    ]
    
    results = []
    
    for scenario in key_scenarios:
        # 查找所有匹配的运行
        runs = df[df['run'].str.match(f'^{scenario}$', na=False)]
        
        if len(runs) == 0:
            print(f"⚠️  {scenario}: 无数据")
            continue
        
        # 提取关键指标
        metrics = ['DR', 'SQR', 'FPR', 'P99']
        
        print(f"\n{'='*60}")
        print(f"{scenario}")
        print(f"{'='*60}")
        print(f"运行次数: {len(runs)}")
        
        for metric in metrics:
            if metric not in runs.columns:
                continue
            
            values = runs[metric].values
            
            if len(values) == 1:
                print(f"{metric:10s}: {values[0]:.4f} (单次运行)")
            else:
                mean, ci_low, ci_high = compute_ci(values)
                std = np.std(values, ddof=1)
                print(f"{metric:10s}: {mean:.4f} ± {std:.4f} [{ci_low:.4f}, {ci_high:.4f}] (n={len(values)})")
            
            results.append({
                'scenario': scenario,
                'metric': metric,
                'n': len(values),
                'mean': np.mean(values) if len(values) > 0 else None,
                'std': np.std(values, ddof=1) if len(values) > 1 else None,
                'ci_low': ci_low if len(values) > 1 else None,
                'ci_high': ci_high if len(values) > 1 else None
            })
    
    # 保存结果
    results_df = pd.DataFrame(results)
    results_df.to_csv('results/confidence_intervals.csv', index=False)
    print(f"\n\n结果已保存到 results/confidence_intervals.csv")
    
    # 生成LaTeX表格
    generate_latex_table(results_df)

def generate_latex_table(df):
    """生成LaTeX表格"""
    print("\n\n=== LaTeX 表格 ===")
    print("\n% 置信区间表格")
    print("\begin{table}[t]")
    print("\caption{Confidence Intervals for Key Results (95\% CI, 3 runs)}")
    print("\label{tab:confidence}")
    print("\small")
    print("\begin{tabular}{@{}lcccc@{}}")
    print("\toprule")
    print("\textbf{Scenario} & \textbf{DR} & \textbf{SQR} & \textbf{FPR} & \textbf{P99 (s)} \\\\")
    print("\midrule")
    
    scenarios = df['scenario'].unique()
    for scenario in scenarios:
        scenario_data = df[df['scenario'] == scenario]
        
        # 提取各指标
        dr = scenario_data[scenario_data['metric'] == 'DR'].iloc[0] if len(scenario_data[scenario_data['metric'] == 'DR']) > 0 else None
        sqr = scenario_data[scenario_data['metric'] == 'SQR'].iloc[0] if len(scenario_data[scenario_data['metric'] == 'SQR']) > 0 else None
        fpr = scenario_data[scenario_data['metric'] == 'FPR'].iloc[0] if len(scenario_data[scenario_data['metric'] == 'FPR']) > 0 else None
        p99 = scenario_data[scenario_data['metric'] == 'P99'].iloc[0] if len(scenario_data[scenario_data['metric'] == 'P99']) > 0 else None
        
        # 格式化输出
        scenario_short = scenario.replace('_', '\_')
        
        def format_metric(m):
            if m is None or pd.isna(m['mean']):
                return '--'
            if m['n'] == 1:
                return f"{m['mean']:.3f}"
            else:
                return f"{m['mean']:.3f} $\pm$ {m['std']:.3f}"
        
        print(f"{scenario_short} & {format_metric(dr) if dr is not None else '--'} & {format_metric(sqr) if sqr is not None else '--'} & {format_metric(fpr) if fpr is not None else '--'} & {format_metric(p99) if p99 is not None else '--'} \\\\")
    
    print("\bottomrule")
    print("\end{tabular}")
    print("\end{table}")

if __name__ == '__main__':
    analyze_repeats()
