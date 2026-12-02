#!/usr/bin/env python3
"""
E14低慢攻击数据分析
针对问题1: 威胁模型与身份假设过强
"""

import pandas as pd
import numpy as np
import json

def analyze_e14_identity_limits(csv_path):
    """
    分析E14数据以确定系统的身份池上界
    
    关键问题:
    1. 在什么身份数N和速率r下,系统SQR开始显著下降?
    2. 给出明确的部署边界
    """
    
    df = pd.read_csv(csv_path)
    
    # 提取E14实验
    e14 = df[df['run'].str.startswith('E14_low_slow')].copy()
    
    if len(e14) == 0:
        print("警告: 没有找到E14数据")
        return None
    
    # 解析参数
    e14['config'] = e14['run'].str.extract(r'__(.*?)_u\d+')[0]
    e14['n_identities'] = e14['run'].str.extract(r'_u(\d+)_')[0].astype(int)
    e14['rate_per_id'] = e14['run'].str.extract(r'_r(\d+)$')[0].astype(int)
    e14['aggregate_rate'] = e14['n_identities'] * e14['rate_per_id']
    
    # 关键配置
    configs_of_interest = ['none', 'proposed', 'cost', 'cost_anomaly', 'cost_rate']
    
    results = {
        'boundary_analysis': {},
        'failure_modes': [],
        'recommendations': {}
    }
    
    # 分析不同配置下的边界
    for config in configs_of_interest:
        config_data = e14[e14['config'] == config]
        
        if len(config_data) == 0:
            continue
        
        # 按身份数分组
        by_identities = []
        
        for n_id in sorted(config_data['n_identities'].unique()):
            id_data = config_data[config_data['n_identities'] == n_id]
            
            # 按速率排序
            id_data = id_data.sort_values('rate_per_id')
            
            summary = {
                'n_identities': int(n_id),
                'rates': []
            }
            
            for _, row in id_data.iterrows():
                rate_info = {
                    'rate_per_id': int(row['rate_per_id']),
                    'aggregate_rate': int(row['aggregate_rate']),
                    'SQR': float(row['SQR']),
                    'cheap_SQR': float(row['cheap_SQR']) if not pd.isna(row['cheap_SQR']) else None,
                    'costly_SQR': float(row['costly_SQR']) if not pd.isna(row['costly_SQR']) else None,
                    'DR': float(row['DR']),
                    'FPR': float(row['FPR'])
                }
                
                summary['rates'].append(rate_info)
                
                # 识别失效模式
                if config == 'proposed':
                    if row['SQR'] < 0.8:  # SQR低于80%认为失效
                        results['failure_modes'].append({
                            'config': config,
                            'n_identities': int(n_id),
                            'rate_per_id': int(row['rate_per_id']),
                            'aggregate_rate': int(row['aggregate_rate']),
                            'SQR': float(row['SQR']),
                            'cheap_SQR': float(row['cheap_SQR']) if not pd.isna(row['cheap_SQR']) else None,
                            'issue': 'SQR < 0.8'
                        })
            
            by_identities.append(summary)
        
        results['boundary_analysis'][config] = by_identities
    
    # 确定边界
    # 分析proposed配置下的SQR阈值
    proposed_data = e14[e14['config'] == 'proposed']
    
    if len(proposed_data) > 0:
        # 找到SQR >= 0.90的最大身份数
        good_performance = proposed_data[proposed_data['SQR'] >= 0.90]
        
        if len(good_performance) > 0:
            max_good_identities = good_performance['n_identities'].max()
            max_good_rate = good_performance[good_performance['n_identities'] == max_good_identities]['rate_per_id'].max()
            
            results['recommendations']['max_identities_high_confidence'] = int(max_good_identities)
            results['recommendations']['max_rate_per_id'] = int(max_good_rate)
        
        # 找到SQR >= 0.80的边界
        acceptable_performance = proposed_data[proposed_data['SQR'] >= 0.80]
        
        if len(acceptable_performance) > 0:
            max_acceptable_identities = acceptable_performance['n_identities'].max()
            max_acceptable_rate = acceptable_performance[acceptable_performance['n_identities'] == max_acceptable_identities]['rate_per_id'].max()
            
            results['recommendations']['max_identities_acceptable'] = int(max_acceptable_identities)
            results['recommendations']['max_rate_per_id_acceptable'] = int(max_acceptable_rate)
    
    return results

def generate_paper_text(analysis_results):
    """生成论文中需要的文字"""
    
    if not analysis_results or 'recommendations' not in analysis_results:
        return "数据不足,无法生成建议"
    
    rec = analysis_results['recommendations']
    
    text = f"""
## 部署边界 (基于E14实验)

GuardSQL的身份级准入控制机制在**有界身份池**场景下有效。基于E14低慢攻击实验,我们给出如下部署边界:

**高置信度边界**:
- 最大活跃身份数: N ≤ {rec.get('max_identities_high_confidence', 'N/A')}
- 最大速率/身份: r ≤ {rec.get('max_rate_per_id', 'N/A')} q/s
- 此时合法查询SQR ≥ 0.90

**可接受边界**:
- 最大活跃身份数: N ≤ {rec.get('max_identities_acceptable', 'N/A')}
- 最大速率/身份: r ≤ {rec.get('max_rate_per_id_acceptable', 'N/A')} q/s
- 此时合法查询SQR ≥ 0.80

**超出边界时的失效模式**:
"""
    
    if 'failure_modes' in analysis_results and analysis_results['failure_modes']:
        for i, failure in enumerate(analysis_results['failure_modes'][:3], 1):
            text += f"\n{i}. N={failure['n_identities']}, r={failure['rate_per_id']} q/s: "
            text += f"SQR={failure['SQR']:.3f}"
            if failure.get('cheap_SQR'):
                text += f", cheap_SQR={failure['cheap_SQR']:.3f}"
    
    text += """

**适用场景**:
- ✓ 企业内部应用 (已知用户集,身份有界)
- ✓ SaaS服务 (租户身份可控)
- ✓ API网关 (客户端数量有限)

**不适用场景**:
- ✗ 开放云环境 (无限Sybil攻击)
- ✗ 公共Web服务 (任意新身份注册)

**缓解策略**:
当部署环境可能超出上述边界时,建议:
1. 增加模板级或关系级聚合配额 (未在当前实现中)
2. 结合网络层DDoS防护
3. 实施严格的身份验证和速率限制
"""
    
    return text

def main():
    import sys
    
    csv_path = sys.argv[1] if len(sys.argv) > 1 else 'results/summary.csv'
    
    print("E14低慢攻击分析 - 身份池边界")
    print("="*80)
    
    results = analyze_e14_identity_limits(csv_path)
    
    if results:
        # 保存详细分析
        output_file = 'e14_boundary_analysis.json'
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(results, f, indent=2, ensure_ascii=False)
        
        print(f"详细分析已保存至: {output_file}")
        
        # 打印关键发现
        print("\n【关键发现】")
        
        if 'recommendations' in results:
            rec = results['recommendations']
            print(f"\n高置信度边界:")
            print(f"  最大身份数: {rec.get('max_identities_high_confidence', 'N/A')}")
            print(f"  最大速率/身份: {rec.get('max_rate_per_id', 'N/A')} q/s")
            
            print(f"\n可接受边界:")
            print(f"  最大身份数: {rec.get('max_identities_acceptable', 'N/A')}")
            print(f"  最大速率/身份: {rec.get('max_rate_per_id_acceptable', 'N/A')} q/s")
        
        if results['failure_modes']:
            print(f"\n失效模式: {len(results['failure_modes'])} 个配置点")
            for failure in results['failure_modes'][:5]:
                print(f"  N={failure['n_identities']}, r={failure['rate_per_id']}: SQR={failure['SQR']:.3f}")
        
        # 生成论文文本
        paper_text = generate_paper_text(results)
        
        with open('e14_paper_text.md', 'w', encoding='utf-8') as f:
            f.write(paper_text)
        
        print(f"\n论文文本已生成: e14_paper_text.md")
        print("\n" + "="*80)
        print(paper_text)
    
if __name__ == '__main__':
    main()
