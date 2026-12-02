#!/usr/bin/env python3
"""
自动化结果生成脚本
从summary.csv生成论文中所有表格，确保数据一致性和可追溯性
"""

import pandas as pd
import numpy as np
from scipy import stats
import json
from pathlib import Path
from typing import Dict, List, Tuple

class GuardSQLResultGenerator:
    def __init__(self, csv_path: str):
        self.df = pd.read_csv(csv_path)
        self.results_log = {}
        
    def log_result(self, table_name: str, metric_name: str, value: float, 
                   run_ids: List[str], calculation: str):
        """记录结果以支持追溯"""
        if table_name not in self.results_log:
            self.results_log[table_name] = {}
        self.results_log[table_name][metric_name] = {
            'value': value,
            'run_ids': run_ids,
            'calculation': calculation,
            'num_runs': len(run_ids)
        }
    
    def get_s_tagged_runs(self, scenario: str, config: str = 'proposed') -> pd.DataFrame:
        """获取带s100/s200/s300标记的运行"""
        pattern = f'^{scenario}__.*{config}.*_s\\d+'
        return self.df[self.df['run'].str.match(pattern, na=False)]
    
    def calculate_ci_95(self, values: np.ndarray) -> Tuple[float, float, float]:
        """计算均值和95% CI边界"""
        if len(values) <= 1:
            return values.mean(), 0, 0
        mean = values.mean()
        ci = stats.t.interval(0.95, len(values)-1, loc=mean, 
                              scale=stats.sem(values))
        margin = ci[1] - mean
        return mean, ci[0], ci[1]
    
    def generate_table1_fairness(self) -> str:
        """生成表1: 成本公平性表格"""
        print("\n【生成表1: Cost Fairness】")
        
        scenarios = ['E4_lowcost', 'E5_highcost', 'E6_slow', 'E7_repeat', 'E8_mixed', 'E10_adaptive']
        configs = {
            'none': 'No defense',
            'qps': 'QPS limit',
            'anomaly': 'Anomaly',
            'cost': 'Cost-aware',
            'proposed': 'Proposed'
        }
        
        rows = []
        
        for scenario in scenarios:
            row_data = {'scenario': scenario}
            
            for config_key, config_label in configs.items():
                # 获取runs
                if config_key == 'proposed':
                    runs = self.get_s_tagged_runs(scenario, 'proposed')
                else:
                    runs = self.df[
                        (self.df['run'].str.contains(scenario)) &
                        (self.df['run'].str.contains(f'__{config_key}'))
                    ]
                
                if len(runs) == 0:
                    cheap_sqr = 0
                    costly_sqr = 0
                else:
                    cheap_sqr_values = runs['cheap_SQR'].values
                    costly_sqr_values = runs['costly_SQR'].values
                    
                    cheap_sqr = cheap_sqr_values.mean()
                    costly_sqr = costly_sqr_values.mean()
                    
                    if config_key == 'proposed' and len(runs) >= 3:
                        # 报告CI
                        _, cheap_ci_lower, cheap_ci_upper = self.calculate_ci_95(cheap_sqr_values)
                        _, costly_ci_lower, costly_ci_upper = self.calculate_ci_95(costly_sqr_values)
                        cheap_str = f"{cheap_sqr:.3f}±{cheap_ci_upper-cheap_sqr:.3f}"
                        costly_str = f"{costly_sqr:.3f}±{costly_ci_upper-costly_sqr:.3f}"
                    else:
                        cheap_str = f"{cheap_sqr:.3f}"
                        costly_str = f"{costly_sqr:.3f}"
                    
                    print(f"  {scenario} {config_key}: lo={cheap_str}, hi={costly_str}")
                
                row_data[f'{config_key}_lo'] = cheap_sqr
                row_data[f'{config_key}_hi'] = costly_sqr
            
            rows.append(row_data)
        
        return rows
    
    def generate_summary_metrics(self) -> Dict:
        """生成摘要中的关键指标"""
        print("\n【生成摘要指标】")
        
        # DR计算方式需要明确定义
        # 选项：E4-E8 或 E4-E10
        scenarios_to_avg = ['E4_lowcost', 'E5_highcost', 'E6_slow', 'E7_repeat', 'E8_mixed']
        
        proposed_runs = self.df[
            (self.df['run'].str.contains('__proposed', na=False)) &
            ~self.df['run'].str.contains('_variant|_smoke|_test')
        ]
        
        key_scenario_runs = proposed_runs[
            proposed_runs['run'].str.contains('|'.join(scenarios_to_avg), regex=True)
        ]
        
        dr_mean = key_scenario_runs['DR'].mean()
        fpr_mean = key_scenario_runs['FPR'].mean()
        sqr_mean = key_scenario_runs['SQR'].mean()
        
        print(f"  DR (E4-E8 avg): {dr_mean:.4f}")
        print(f"  FPR: {fpr_mean:.6f}")
        print(f"  SQR: {sqr_mean:.4f}")
        
        # 低成本flood具体数据
        e4_runs = self.df[self.df['run'].str.contains('E4.*proposed')]
        if len(e4_runs) > 0:
            print(f"  E4 (low-cost flood):")
            print(f"    P99: {e4_runs['P99'].mean():.1f}ms (mean of {len(e4_runs)} runs)")
            print(f"    expensive SQR: {e4_runs['costly_SQR'].mean():.3f}")
        
        return {
            'dr_e4_e8': dr_mean,
            'fpr': fpr_mean,
            'sqr': sqr_mean
        }
    
    def generate_result_table(self) -> pd.DataFrame:
        """生成一个统一的结果表"""
        print("\n【生成统一结果表】")
        
        # 只包含有明确标记的runs
        result_rows = []
        
        for scenario in ['E4_lowcost', 'E5_highcost', 'E6_slow', 'E7_repeat', 'E10_adaptive']:
            for config in ['proposed']:
                runs = self.get_s_tagged_runs(scenario, config)
                
                if len(runs) == 0:
                    continue
                
                for seed in [100, 200, 300]:
                    seed_runs = runs[runs['run'].str.contains(f'_s{seed}|_{seed}')]
                    
                    if len(seed_runs) > 0:
                        for _, row in seed_runs.iterrows():
                            result_rows.append({
                                'Scenario': scenario,
                                'Seed': seed,
                                'Run': row['run'],
                                'DR': row['DR'],
                                'FPR': row['FPR'],
                                'SQR': row['SQR'],
                                'P99': row['P99'],
                                'cheap_SQR': row['cheap_SQR'],
                                'costly_SQR': row['costly_SQR'],
                                'active_DR': row['active_DR']
                            })
        
        result_df = pd.DataFrame(result_rows)
        print(f"  Generated {len(result_df)} rows of verified results")
        
        return result_df
    
    def save_results(self, output_dir: str = '.'):
        """保存所有结果和日志"""
        print(f"\n【保存结果到 {output_dir}】")
        
        # 保存结果日志
        log_path = Path(output_dir) / 'result_generation_log.json'
        with open(log_path, 'w') as f:
            json.dump(self.results_log, f, indent=2)
        print(f"  ✓ {log_path}")
        
        # 保存统一的结果表
        result_df = self.generate_result_table()
        result_path = Path(output_dir) / 'results_unified.csv'
        result_df.to_csv(result_path, index=False)
        print(f"  ✓ {result_path}")
        
        # 生成摘要指标
        summary = self.generate_summary_metrics()
        summary_path = Path(output_dir) / 'summary_metrics.json'
        with open(summary_path, 'w') as f:
            json.dump(summary, f, indent=2)
        print(f"  ✓ {summary_path}")
        
        return result_df, summary

def main():
    print("="*80)
    print("GuardSQL 结果生成器")
    print("="*80)
    
    # 加载数据
    csv_file = 'results/summary_new.csv'
    print(f"\n加载数据: {csv_file}")
    
    generator = GuardSQLResultGenerator(csv_file)
    print(f"✓ 加载 {len(generator.df)} 条记录")
    
    # 生成结果
    result_df, summary = generator.save_results('.')
    
    # 打印验证信息
    print("\n【验证关键指标】")
    print(f"摘要中声称的DR: 0.827")
    print(f"统一计算的DR (E4-E8): {summary['dr_e4_e8']:.4f}")
    print(f"差异: {abs(summary['dr_e4_e8'] - 0.827):.4f}")
    
    print("\n" + "="*80)
    print("生成完成！")
    print("="*80)

if __name__ == '__main__':
    main()
