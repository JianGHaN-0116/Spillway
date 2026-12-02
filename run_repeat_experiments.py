#!/usr/bin/env python3
"""
补充关键场景的重复实验
针对问题2: 统计严谨性不足
"""

import subprocess
import sys
import time
from datetime import datetime

# 实验配置
CRITICAL_EXPERIMENTS = [
    # P0 - 论文主结论必须有置信区间
    ("E4_lowcost", "proposed", [100, 200, 300]),
    ("E5_highcost", "proposed", [100, 200, 300]),
    ("E6_slow", "proposed", [100, 200, 300]),
    ("E7_repeat", "proposed", [100, 200, 300]),
    ("E10_adaptive", "proposed", [100, 200, 300]),
]

BASELINE_EXPERIMENTS = [
    # P1 - 基线对比需要置信区间
    ("E4_lowcost", "anomaly", [100, 200, 300]),
    ("E4_lowcost", "cost", [100, 200, 300]),
    ("E5_highcost", "anomaly", [100, 200, 300]),
    ("E5_highcost", "cost", [100, 200, 300]),
    ("E6_slow", "anomaly", [100, 200, 300]),
    ("E6_slow", "cost", [100, 200, 300]),
]

def run_experiment(scenario, config, seed, output_suffix=""):
    """运行单个实验"""
    
    output_file = f"results/{scenario}__{config}_r{output_suffix}.log"
    
    cmd = [
        "python", "experiments/run_experiment.py",
        "--scenario", scenario,
        "--config", config,
        "--seed", str(seed),
        "--output", output_file
    ]
    
    print(f"\n{'='*80}")
    print(f"[{datetime.now().strftime('%H:%M:%S')}] 运行: {scenario}__{config} (seed={seed})")
    print(f"{'='*80}")
    
    try:
        start_time = time.time()
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=300  # 5分钟超时
        )
        elapsed = time.time() - start_time
        
        if result.returncode == 0:
            print(f"✓ 完成 ({elapsed:.1f}秒)")
            print(f"  输出: {output_file}")
            return True
        else:
            print(f"✗ 失败 (退出码: {result.returncode})")
            print(f"  stdout: {result.stdout[:500]}")
            print(f"  stderr: {result.stderr[:500]}")
            return False
            
    except subprocess.TimeoutExpired:
        print(f"✗ 超时 (>300秒)")
        return False
    except Exception as e:
        print(f"✗ 异常: {e}")
        return False

def main():
    print("GuardSQL 补充实验 - 统计严谨性")
    print("="*80)
    print(f"开始时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print()
    
    # 运行P0实验
    print("\n【阶段1: P0关键实验】\n")
    p0_total = len(CRITICAL_EXPERIMENTS) * 3
    p0_success = 0
    
    for i, (scenario, config, seeds) in enumerate(CRITICAL_EXPERIMENTS, 1):
        print(f"\n进度: {i}/{len(CRITICAL_EXPERIMENTS)} - {scenario}")
        
        for j, seed in enumerate(seeds, 1):
            success = run_experiment(scenario, config, seed, f"s{seed}")
            if success:
                p0_success += 1
            
            # 休息一下，避免过载
            if j < len(seeds):
                print("  休息5秒...")
                time.sleep(5)
        
        print(f"  {scenario} 完成: {sum([run_experiment(scenario, config, seed, f's{seed}') for seed in seeds])}/{len(seeds)}")
    
    print(f"\n【P0阶段完成】 成功: {p0_success}/{p0_total}")
    
    # 询问是否继续P1
    response = input("\n是否继续运行P1基线实验? (y/n): ")
    
    if response.lower() == 'y':
        print("\n【阶段2: P1基线实验】\n")
        p1_total = len(BASELINE_EXPERIMENTS) * 3
        p1_success = 0
        
        for i, (scenario, config, seeds) in enumerate(BASELINE_EXPERIMENTS, 1):
            print(f"\n进度: {i}/{len(BASELINE_EXPERIMENTS)} - {scenario}_{config}")
            
            for j, seed in enumerate(seeds, 1):
                success = run_experiment(scenario, config, seed, f"s{seed}")
                if success:
                    p1_success += 1
                
                if j < len(seeds):
                    print("  休息5秒...")
                    time.sleep(5)
        
        print(f"\n【P1阶段完成】 成功: {p1_success}/{p1_total}")
    
    print("\n" + "="*80)
    print(f"全部完成: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("="*80)
    
    print("\n下一步:")
    print("1. 运行聚合脚本: python analysis/aggregate.py")
    print("2. 重新计算统计量: python analysis/analyze_stats.py results/summary_with_repeats.csv")
    print("3. 更新论文表格")

if __name__ == '__main__':
    main()
