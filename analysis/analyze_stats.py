#!/usr/bin/env python3
"""
分析现有实验数据的统计特性
针对问题2: 评估规模与统计严谨性
"""

import pandas as pd
import numpy as np
from collections import defaultdict
import json

def analyze_experiment_repetitions(csv_path):
    """分析每个实验场景的重复次数和统计量"""
    
    df = pd.read_csv(csv_path)
    
    # 提取场景名称（去除配置后缀）
    df['scenario'] = df['run'].str.extract(r'^(E\d+_\w+)__')[0]
    df['config'] = df['run'].str.extract(r'__(.*?)(?:_q\d+|_a\d+)?$')[0]
    
    # 统计每个场景的重复次数
    repetition_stats = defaultdict(dict)
    
    # 主要场景列表
    main_scenarios = [
        'E1_normal', 'E2_olap', 'E3_burst',
        'E4_lowcost', 'E5_highcost', 'E6_slow', 
        'E7_repeat', 'E8_mixed', 'E9_burst', 'E10_adaptive'
    ]
    
    # 主要配置
    main_configs = ['none', 'qps', 'anomaly', 'cost', 'proposed']
    
    results = {
        'summary': {},
        'by_scenario': {},
        'confidence_intervals': {},
        'variance_analysis': {}
    }
    
    for scenario in main_scenarios:
        if scenario not in df['scenario'].values:
            continue
            
        scenario_data = df[df['scenario'] == scenario]
        
        results['by_scenario'][scenario] = {}
        
        for config in main_configs:
            config_data = scenario_data[scenario_data['config'] == config]
            
            if len(config_data) == 0:
                continue
            
            n_reps = len(config_data)
            
            # 关键指标
            metrics = {
                'SQR': config_data['SQR'].values,
                'DR': config_data['DR'].values,
                'FPR': config_data['FPR'].values,
                'P99': config_data['P99'].values,
                'cheap_SQR': config_data['cheap_SQR'].values,
                'costly_SQR': config_data['costly_SQR'].values
            }
            
            stats = {
                'n_repetitions': n_reps,
                'metrics': {}
            }
            
            for metric_name, values in metrics.items():
                # 过滤NaN
                valid_values = values[~np.isnan(values)]
                
                if len(valid_values) == 0:
                    continue
                    
                mean_val = np.mean(valid_values)
                std_val = np.std(valid_values, ddof=1) if len(valid_values) > 1 else 0.0
                
                # 95% 置信区间 (t分布)
                if len(valid_values) > 1:
                    from scipy import stats as scipy_stats
                    ci_95 = scipy_stats.t.interval(
                        0.95, 
                        len(valid_values)-1, 
                        loc=mean_val, 
                        scale=scipy_stats.sem(valid_values)
                    )
                    ci_width = ci_95[1] - ci_95[0]
                else:
                    ci_95 = (mean_val, mean_val)
                    ci_width = 0.0
                
                stats['metrics'][metric_name] = {
                    'mean': float(mean_val),
                    'std': float(std_val),
                    'min': float(np.min(valid_values)),
                    'max': float(np.max(valid_values)),
                    'ci_95_lower': float(ci_95[0]),
                    'ci_95_upper': float(ci_95[1]),
                    'ci_width': float(ci_width),
                    'cv': float(std_val / mean_val) if mean_val > 0 else 0.0  # coefficient of variation
                }
            
            results['by_scenario'][scenario][config] = stats
    
    # 总体统计
    all_runs = len(df)
    unique_scenarios = df['scenario'].nunique()
    
    # 统计重复次数分布
    rep_counts = []
    for scenario in main_scenarios:
        if scenario not in df['scenario'].values:
            continue
        scenario_data = df[df['scenario'] == scenario]
        for config in main_configs:
            config_data = scenario_data[scenario_data['config'] == config]
            if len(config_data) > 0:
                rep_counts.append(len(config_data))
    
    results['summary'] = {
        'total_runs': all_runs,
        'unique_scenarios': unique_scenarios,
        'repetition_distribution': {
            'mean': float(np.mean(rep_counts)) if rep_counts else 0,
            'median': float(np.median(rep_counts)) if rep_counts else 0,
            'min': int(np.min(rep_counts)) if rep_counts else 0,
            'max': int(np.max(rep_counts)) if rep_counts else 0,
            'single_run_count': sum(1 for x in rep_counts if x == 1),
            'multi_run_count': sum(1 for x in rep_counts if x > 1)
        }
    }
    
    return results

def identify_critical_issues(stats_results):
    """识别关键统计问题"""
    
    issues = {
        'single_run_experiments': [],
        'high_variance_metrics': [],
        'wide_confidence_intervals': [],
        'recommendations': []
    }
    
    for scenario, configs in stats_results['by_scenario'].items():
        for config, stats in configs.items():
            n_reps = stats['n_repetitions']
            
            # 问题1: 单次运行
            if n_reps == 1:
                issues['single_run_experiments'].append({
                    'scenario': scenario,
                    'config': config,
                    'priority': 'HIGH' if 'proposed' in config else 'MEDIUM'
                })
            
            # 问题2: 高方差
            for metric_name, metric_stats in stats['metrics'].items():
                cv = metric_stats['cv']
                if cv > 0.15 and n_reps > 1:  # CV > 15%
                    issues['high_variance_metrics'].append({
                        'scenario': scenario,
                        'config': config,
                        'metric': metric_name,
                        'cv': cv,
                        'mean': metric_stats['mean'],
                        'std': metric_stats['std']
                    })
                
                # 问题3: 置信区间过宽
                if 'ci_width' in metric_stats:
                    ci_width = metric_stats['ci_width']
                    mean = metric_stats['mean']
                    if mean > 0 and (ci_width / mean) > 0.3:  # CI宽度 > 30% of mean
                        issues['wide_confidence_intervals'].append({
                            'scenario': scenario,
                            'config': config,
                            'metric': metric_name,
                            'ci_width_ratio': ci_width / mean,
                            'n_reps': n_reps
                        })
    
    # 生成建议
    if issues['single_run_experiments']:
        issues['recommendations'].append({
            'priority': 'HIGH',
            'issue': f"{len(issues['single_run_experiments'])} 个实验场景只有单次运行",
            'action': '需要至少3次重复以计算置信区间'
        })
    
    if issues['high_variance_metrics']:
        issues['recommendations'].append({
            'priority': 'MEDIUM',
            'issue': f"{len(issues['high_variance_metrics'])} 个指标显示高方差 (CV>15%)",
            'action': '需要增加重复次数或在论文中报告方差'
        })
    
    if issues['wide_confidence_intervals']:
        issues['recommendations'].append({
            'priority': 'MEDIUM',
            'issue': f"{len(issues['wide_confidence_intervals'])} 个指标置信区间过宽",
            'action': '需要更多重复或在论文中明确说明不确定性'
        })
    
    return issues

if __name__ == '__main__':
    import sys
    
    csv_path = sys.argv[1] if len(sys.argv) > 1 else 'results/summary.csv'
    
    print(f"分析实验数据: {csv_path}")
    print("="*80)
    
    try:
        results = analyze_experiment_repetitions(csv_path)
        
        print("\n【总体统计】")
        print(f"  总运行次数: {results['summary']['total_runs']}")
        print(f"  独立场景数: {results['summary']['unique_scenarios']}")
        rep_dist = results['summary']['repetition_distribution']
        print(f"  重复次数: 平均={rep_dist['mean']:.1f}, 中位数={rep_dist['median']:.0f}, 范围=[{rep_dist['min']}, {rep_dist['max']}]")
        print(f"  单次运行: {rep_dist['single_run_count']} 个")
        print(f"  多次运行: {rep_dist['multi_run_count']} 个")
        
        # 识别问题
        issues = identify_critical_issues(results)
        
        print("\n【关键问题】")
        for rec in issues['recommendations']:
            print(f"\n  [{rec['priority']}] {rec['issue']}")
            print(f"        → {rec['action']}")
        
        # 输出详细JSON
        output_file = 'statistical_analysis.json'
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump({
                'statistics': results,
                'issues': issues
            }, f, indent=2, ensure_ascii=False)
        
        print(f"\n详细分析已保存至: {output_file}")
        
        # 显示几个关键场景的统计
        print("\n【关键场景统计 (E4-E8 + E10 proposed配置)】")
        key_scenarios = ['E4_lowcost', 'E5_highcost', 'E6_slow', 'E7_repeat', 'E8_mixed', 'E10_adaptive']
        
        for scenario in key_scenarios:
            if scenario in results['by_scenario'] and 'proposed' in results['by_scenario'][scenario]:
                stats = results['by_scenario'][scenario]['proposed']
                print(f"\n  {scenario} (n={stats['n_repetitions']}):")
                
                for metric in ['SQR', 'DR', 'FPR', 'P99']:
                    if metric in stats['metrics']:
                        m = stats['metrics'][metric]
                        print(f"    {metric:10s}: {m['mean']:.3f} ± {m['std']:.3f}  (CI: [{m['ci_95_lower']:.3f}, {m['ci_95_upper']:.3f}])")
        
    except Exception as e:
        print(f"错误: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
