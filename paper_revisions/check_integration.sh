#!/bin/bash

echo '检查返修材料集成状态:'
echo '================================'

# m1_algorithm.tex - 应该有算法伪代码
if grep -q 'begin{algorithm}' ../paper/main.tex; then
    echo '✓ m1_algorithm.tex (算法伪代码已存在)'
else
    echo '✗ m1_algorithm.tex (缺少算法伪代码)'
fi

# m1_example.tex - 数值示例
if grep -q 'ex:trust_queue' ../paper/main.tex; then
    echo '✓ m1_example.tex (数值示例已存在)'
else
    echo '✗ m1_example.tex (缺少数值示例)'
fi

# m1_feature_table.tex - 特征表
if grep -q 'tab:features' ../paper/main.tex; then
    echo '✓ m1_feature_table.tex (特征表已存在)'
else
    echo '✗ m1_feature_table.tex (缺少特征表)'
fi

# m2_execution_order.tex - 执行顺序
if grep -q 'subsec:execution_order' ../paper/main.tex; then
    echo '✓ m2_execution_order.tex (执行顺序已存在)'
else
    echo '✗ m2_execution_order.tex (缺少执行顺序)'
fi

# m3_hardware_details.tex - 硬件配置
if grep -q 'sec:hardware' ../paper/main.tex; then
    echo '✓ m3_hardware_details.tex (硬件配置已存在)'
else
    echo '✗ m3_hardware_details.tex (缺少硬件配置)'
fi

# m4_repeatability.tex - 可重复性
if grep -q 'sec:repeatability' ../paper/main.tex; then
    echo '✓ m4_repeatability.tex (可重复性已存在)'
else
    echo '✗ m4_repeatability.tex (缺少可重复性)'
fi

# m5_proxy_scalability.tex - 代理可扩展性
if grep -q 'para:proxy_scalability' ../paper/main.tex; then
    echo '✓ m5_proxy_scalability.tex (代理可扩展性已存在)'
else
    echo '✗ m5_proxy_scalability.tex (缺少代理可扩展性)'
fi

# m6_portability.tex - 数据库移植性
if grep -q 'para:portability' ../paper/main.tex; then
    echo '✓ m6_portability.tex (数据库移植性已存在)'
else
    echo '✗ m6_portability.tex (缺少数据库移植性)'
fi

# m7_related_work_enhanced.tex - 相关工作增强
if grep -q 'subsec:enhanced_related' ../paper/main.tex; then
    echo '✓ m7_related_work_enhanced.tex (相关工作增强已存在)'
else
    echo '✗ m7_related_work_enhanced.tex (缺少相关工作增强)'
fi

echo '================================'
