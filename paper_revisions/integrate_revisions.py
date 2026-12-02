#!/usr/bin/env python3
"""
论文返修集成脚本
将m1-m8的返修内容整合到论文主文件中
"""

import os
import re
import shutil
from datetime import datetime

def backup_paper():
    """备份原始论文"""
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    backup_dir = f'paper_backup_{timestamp}'
    os.makedirs(backup_dir, exist_ok=True)
    shutil.copy('main.tex', f'{backup_dir}/main.tex')
    shutil.copy('references.bib', f'{backup_dir}/references.bib')
    print(f"✓ 论文已备份到 {backup_dir}/")
    return backup_dir

def integrate_feature_table():
    """集成m1: 特征定义表"""
    print("\n=== 集成 m1: 特征定义表 ===")

    with open('main.tex', 'r', encoding='utf-8') as f:
        content = f.read()

    # 在Section 4.1 Feature Views后插入表格
    insert_marker = r'(\\subsection\{Feature Views\}.*?)(\\subsection\{Risk Fusion\})'

    with open('../paper_revisions/m1_feature_table.tex', 'r', encoding='utf-8') as f:
        table_content = f.read()

    # 检查是否已存在该表格
    if 'tab:features' in content:
        print("  ⚠️  特征定义表已存在，跳过")
        return False

    # 插入表格
    content = re.sub(
        insert_marker,
        r'\1\n\n' + table_content + r'\n\n\2',
        content,
        flags=re.DOTALL
    )

    with open('main.tex', 'w', encoding='utf-8') as f:
        f.write(content)

    print("  ✓ 特征定义表已插入")
    return True

def integrate_algorithm():
    """集成m1: 算法伪代码"""
    print("\n=== 集成 m1: 算法伪代码 ===")

    with open('main.tex', 'r', encoding='utf-8') as f:
        content = f.read()

    # 在Section 4之后插入算法
    insert_marker = r'(\\section\{Design of \\sys\}.*?)(\\subsection\{Feature Views\})'

    with open('../paper_revisions/m1_algorithm.tex', 'r', encoding='utf-8') as f:
        algo_content = f.read()

    if 'alg:guardsql' in content:
        print("  ⚠️  算法伪代码已存在，跳过")
        return False

    content = re.sub(
        insert_marker,
        r'\1\n\n' + algo_content + r'\n\n\2',
        content,
        flags=re.DOTALL
    )

    with open('main.tex', 'w', encoding='utf-8') as f:
        f.write(content)

    print("  ✓ 算法伪代码已插入")
    return True

def integrate_example():
    """集成m1: 数值示例"""
    print("\n=== 集成 m1: 数值示例 ===")

    with open('main.tex', 'r', encoding='utf-8') as f:
        content = f.read()

    # 在Risk Fusion小节后插入示例
    insert_marker = r'(\\subsection\{Risk Fusion\}.*?)(\\subsection\{Cost-Isolated Priority Scheduling\})'

    with open('../paper_revisions/m1_example.tex', 'r', encoding='utf-8') as f:
        example_content = f.read()

    if 'ex:trust_queue' in content:
        print("  ⚠️  数值示例已存在，跳过")
        return False

    content = re.sub(
        insert_marker,
        r'\1\n\n' + example_content + r'\n\n\2',
        content,
        flags=re.DOTALL
    )

    with open('main.tex', 'w', encoding='utf-8') as f:
        f.write(content)

    print("  ✓ 数值示例已插入")
    return True

def integrate_execution_semantics():
    """集成m2: 执行顺序和并发语义"""
    print("\n=== 集成 m2: 执行语义 ===")

    with open('main.tex', 'r', encoding='utf-8') as f:
        content = f.read()

    # 在Section 4最后或Implementation Notes后插入
    insert_marker = r'(\\subsection\{Implementation Notes\}.*?)(\\section\{Experimental Setup\})'

    with open('../paper_revisions/m2_execution_order.tex', 'r', encoding='utf-8') as f:
        semantics_content = f.read()

    if 'sec:execution_semantics' in content:
        print("  ⚠️  执行语义已存在，跳过")
        return False

    content = re.sub(
        insert_marker,
        r'\1\n\n' + semantics_content + r'\n\n\2',
        content,
        flags=re.DOTALL
    )

    with open('main.tex', 'w', encoding='utf-8') as f:
        f.write(content)

    print("  ✓ 执行语义已插入")
    return True

def integrate_hardware_details():
    """集成m3: 硬件配置详情"""
    print("\n=== 集成 m3: 硬件配置 ===")

    with open('main.tex', 'r', encoding='utf-8') as f:
        content = f.read()

    # 在Experimental Setup节开头插入或替换现有硬件描述
    insert_marker = r'(\\section\{Experimental Setup\})(.*?)(\\subsection)'

    with open('../paper_revisions/m3_hardware_details.tex', 'r', encoding='utf-8') as f:
        hardware_content = f.read()

    if 'sec:hardware' in content:
        print("  ⚠️  硬件配置已存在，跳过")
        return False

    # 插入到Section 5开头
    content = re.sub(
        insert_marker,
        r'\1\n\n' + hardware_content + r'\n\n\3',
        content,
        flags=re.DOTALL,
        count=1
    )

    with open('main.tex', 'w', encoding='utf-8') as f:
        f.write(content)

    print("  ✓ 硬件配置已插入")
    return True

def integrate_repeatability():
    """集成m4: 可重复性说明"""
    print("\n=== 集成 m4: 可重复性 ===")

    with open('main.tex', 'r', encoding='utf-8') as f:
        content = f.read()

    # 在Experimental Setup节末尾插入
    insert_marker = r'(\\section\{Experimental Setup\}.*?)(\\section\{Experimental Results\})'

    with open('../paper_revisions/m4_repeatability.tex', 'r', encoding='utf-8') as f:
        repeat_content = f.read()

    if 'sec:repeatability' in content:
        print("  ⚠️  可重复性说明已存在，跳过")
        return False

    content = re.sub(
        insert_marker,
        r'\1\n\n' + repeat_content + r'\n\n\2',
        content,
        flags=re.DOTALL
    )

    with open('main.tex', 'w', encoding='utf-8') as f:
        f.write(content)

    print("  ✓ 可重复性说明已插入")
    return True

def integrate_scalability():
    """集成m5: 代理扩展性讨论"""
    print("\n=== 集成 m5: 代理扩展性 ===")

    with open('main.tex', 'r', encoding='utf-8') as f:
        content = f.read()

    # 在Discussion节插入
    insert_marker = r'(\\section\{Discussion and Limitations\}.*?)(\\section\{Conclusion\})'

    with open('../paper_revisions/m5_proxy_scalability.tex', 'r', encoding='utf-8') as f:
        scalability_content = f.read()

    if 'sec:proxy_scalability' in content:
        print("  ⚠️  扩展性讨论已存在，跳过")
        return False

    content = re.sub(
        insert_marker,
        r'\1\n\n' + scalability_content + r'\n\n\2',
        content,
        flags=re.DOTALL
    )

    with open('main.tex', 'w', encoding='utf-8') as f:
        f.write(content)

    print("  ✓ 扩展性讨论已插入")
    return True

def integrate_portability():
    """集成m6: 跨数据库兼容性"""
    print("\n=== 集成 m6: 跨数据库兼容性 ===")

    with open('main.tex', 'r', encoding='utf-8') as f:
        content = f.read()

    # 在Discussion节插入
    insert_marker = r'(\\section\{Discussion and Limitations\}.*?)(\\section\{Conclusion\})'

    with open('../paper_revisions/m6_portability.tex', 'r', encoding='utf-8') as f:
        portability_content = f.read()

    if 'sec:portability' in content:
        print("  ⚠️  兼容性讨论已存在，跳过")
        return False

    content = re.sub(
        insert_marker,
        r'\1\n\n' + portability_content + r'\n\n\2',
        content,
        flags=re.DOTALL
    )

    with open('main.tex', 'w', encoding='utf-8') as f:
        f.write(content)

    print("  ✓ 兼容性讨论已插入")
    return True

def update_related_work():
    """更新m7: 相关工作"""
    print("\n=== 更新 m7: 相关工作 ===")

    with open('main.tex', 'r', encoding='utf-8') as f:
        content = f.read()

    # 替换整个Related Work节
    with open('../paper_revisions/m7_related_work_enhanced.tex', 'r', encoding='utf-8') as f:
        new_related_work = f.read()

    # 找到Related Work节并替换
    pattern = r'\\section\{Related Work\}.*?(?=\\section\{Threat Model)'

    if re.search(pattern, content, re.DOTALL):
        content = re.sub(
            pattern,
            new_related_work + '\n\n',
            content,
            flags=re.DOTALL
        )

        with open('main.tex', 'w', encoding='utf-8') as f:
            f.write(content)

        print("  ✓ 相关工作已更新")
        return True
    else:
        print("  ⚠️  未找到Related Work节，请手动插入")
        return False

def main():
    """主函数"""
    print("="*60)
    print("GuardSQL 论文返修集成工具")
    print("="*60)

    # 切换到paper目录
    os.chdir('/root/dasfaa/paper')

    # 备份原始论文
    backup_dir = backup_paper()

    # 执行集成
    changes = []

    if integrate_feature_table():
        changes.append("m1: 特征定义表")

    if integrate_algorithm():
        changes.append("m1: 算法伪代码")

    if integrate_example():
        changes.append("m1: 数值示例")

    if integrate_execution_semantics():
        changes.append("m2: 执行语义")

    if integrate_hardware_details():
        changes.append("m3: 硬件配置")

    if integrate_repeatability():
        changes.append("m4: 可重复性")

    if integrate_scalability():
        changes.append("m5: 扩展性")

    if integrate_portability():
        changes.append("m6: 兼容性")

    if update_related_work():
        changes.append("m7: 相关工作")

    # 输出摘要
    print("\n" + "="*60)
    print("集成完成!")
    print("="*60)
    print(f"备份位置: {backup_dir}/")
    print(f"完成的修改: {len(changes)}/9")
    for change in changes:
        print(f"  ✓ {change}")

    print("\n下一步:")
    print("  1. 运行 pdflatex main.tex 编译论文")
    print("  2. 检查编译错误和警告")
    print("  3. 查看生成的PDF，验证格式")
    print("  4. 运行 bibtex main && pdflatex main.tex (两次) 处理引用")

if __name__ == '__main__':
    main()
