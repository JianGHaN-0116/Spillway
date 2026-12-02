#!/bin/bash
# GuardSQL关键场景重复实验 - P0优先级
# 针对统计严谨性问题

set -e

cd ~/dasfaa
source venv/bin/activate

echo "=========================================="
echo "GuardSQL P0关键实验重复"
echo "开始时间: $(date '+%Y-%m-%d %H:%M:%S')"
echo "=========================================="
echo ""

# 定义需要重复的关键实验
SCENARIOS=("E4_lowcost" "E5_highcost" "E6_slow" "E7_repeat" "E10_adaptive")
SEEDS=(100 200 300)
CONFIG="proposed"

total=$((${#SCENARIOS[@]} * ${#SEEDS[@]}))
completed=0

for scenario in "${SCENARIOS[@]}"; do
    echo ""
    echo "=========================================="
    echo "场景: $scenario"
    echo "=========================================="
    
    for seed in "${SEEDS[@]}"; do
        ((completed++))
        
        output_file="results/${scenario}__${CONFIG}_r${seed}.log"
        
        echo ""
        echo "[$completed/$total] 运行: $scenario (seed=$seed)"
        echo "  时间: $(date '+%H:%M:%S')"
        
        # 运行实验
        python experiments/run_experiment.py \
            --scenario "$scenario" \
            --config "$CONFIG" \
            --seed "$seed" \
            --output "$output_file"
        
        if [ $? -eq 0 ]; then
            echo "  ✓ 完成"
        else
            echo "  ✗ 失败"
        fi
        
        # 短暂休息
        sleep 3
    done
done

echo ""
echo "=========================================="
echo "P0实验完成"
echo "结束时间: $(date '+%Y-%m-%d %H:%M:%S')"
echo "成功: $completed/$total"
echo "=========================================="
echo ""
echo "下一步:"
echo "  1. 运行聚合: python analysis/aggregate.py"
echo "  2. 重新分析: python analysis/analyze_stats.py results/summary_with_repeats.csv"
echo ""
