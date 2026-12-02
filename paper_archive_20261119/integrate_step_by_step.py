#!/usr/bin/env python3
"""
分步骤集成返修材料到论文
"""
import sys

def read_file(path):
    with open(path, 'r', encoding='utf-8') as f:
        return f.read()

def write_file(path, content):
    with open(path, 'w', encoding='utf-8') as f:
        f.write(content)

def insert_after_line(content, line_num, insert_text):
    """在指定行号后插入文本"""
    lines = content.split('\n')
    lines.insert(line_num, insert_text)
    return '\n'.join(lines)

def insert_before_pattern(content, pattern, insert_text):
    """在匹配的模式前插入文本"""
    lines = content.split('\n')
    for i, line in enumerate(lines):
        if pattern in line:
            lines.insert(i, insert_text)
            return '\n'.join(lines), i
    return content, -1

def insert_after_pattern(content, pattern, insert_text):
    """在匹配的模式后插入文本"""
    lines = content.split('\n')
    for i, line in enumerate(lines):
        if pattern in line:
            lines.insert(i + 1, insert_text)
            return '\n'.join(lines), i + 1
    return content, -1

# 主程序
if len(sys.argv) < 2:
    print('用法: python3 integrate_step_by_step.py <步骤号>')
    print('步骤1: 插入特征表 (§4.1后)')
    print('步骤2: 插入算法 (§4开头)')
    print('步骤3: 插入硬件配置 (§5开头)')
    print('步骤4: 插入可重复性 (§5末尾)')
    print('步骤5: 插入数值示例 (§4.2后)')
    print('步骤6: 插入执行语义 (§4.5后)')
    print('步骤7: 替换相关工作 (§2)')
    print('步骤8: 插入扩展性讨论 (§7)')
    print('步骤9: 插入兼容性讨论 (§7)')
    sys.exit(1)

step = int(sys.argv[1])

# 读取主文件
main_content = read_file('main.tex')

if step == 1:
    print('步骤1: 插入特征表到 §4.1 Feature Views 后')
    insert_content = read_file('../paper_revisions/m1_feature_table.tex')
    # 在 \subsection{Risk Fusion} 之前插入
    main_content, pos = insert_before_pattern(main_content, r'\subsection{Risk Fusion}', insert_content)
    if pos > 0:
        write_file('main.tex', main_content)
        print(f'✓ 特征表已插入到第{pos}行')
    else:
        print('✗ 未找到插入位置')

elif step == 2:
    print('步骤2: 插入算法到 §4 Design 开头')
    insert_content = read_file('../paper_revisions/m1_algorithm.tex')
    # 在 \section{Design of \sys} 后插入
    main_content, pos = insert_after_pattern(main_content, r'\section{Design of \sys}', insert_content)
    if pos > 0:
        write_file('main.tex', main_content)
        print(f'✓ 算法已插入到第{pos}行')
    else:
        print('✗ 未找到插入位置')

elif step == 3:
    print('步骤3: 插入硬件配置到 §5 Experimental Setup 开头')
    insert_content = read_file('../paper_revisions/m3_hardware_details.tex')
    # 在 \section{Experimental Setup} 后插入
    main_content, pos = insert_after_pattern(main_content, r'\section{Experimental Setup}', insert_content)
    if pos > 0:
        write_file('main.tex', main_content)
        print(f'✓ 硬件配置已插入到第{pos}行')
    else:
        print('✗ 未找到插入位置')

elif step == 4:
    print('步骤4: 插入可重复性到 §5 末尾（§6之前）')
    insert_content = read_file('../paper_revisions/m4_repeatability.tex')
    # 在 \section{Experimental Results} 之前插入
    main_content, pos = insert_before_pattern(main_content, r'\section{Experimental Results}', insert_content)
    if pos > 0:
        write_file('main.tex', main_content)
        print(f'✓ 可重复性说明已插入到第{pos}行')
    else:
        print('✗ 未找到插入位置')

elif step == 5:
    print('步骤5: 插入数值示例到 §4.2 Risk Fusion 后')
    insert_content = read_file('../paper_revisions/m1_example.tex')
    # 在 \subsection{Cost-Isolated Priority Scheduling} 之前插入
    main_content, pos = insert_before_pattern(main_content, r'\subsection{Cost-Isolated Priority Scheduling}', insert_content)
    if pos > 0:
        write_file('main.tex', main_content)
        print(f'✓ 数值示例已插入到第{pos}行')
    else:
        print('✗ 未找到插入位置')

elif step == 6:
    print('步骤6: 插入执行语义到 §4.5 Implementation Notes 后')
    insert_content = read_file('../paper_revisions/m2_execution_order.tex')
    # 在 \section{Experimental Setup} 之前插入
    main_content, pos = insert_before_pattern(main_content, r'\section{Experimental Setup}', insert_content)
    if pos > 0:
        write_file('main.tex', main_content)
        print(f'✓ 执行语义已插入到第{pos}行')
    else:
        print('✗ 未找到插入位置')

elif step == 7:
    print('步骤7: 替换相关工作 §2')
    # 找到 \section{Related Work} 和 \section{Threat Model} 之间的内容并替换
    lines = main_content.split('\n')
    start_idx = -1
    end_idx = -1
    for i, line in enumerate(lines):
        if r'\section{Related Work}' in line:
            start_idx = i
        elif r'\section{Threat Model' in line and start_idx >= 0:
            end_idx = i
            break
    
    if start_idx >= 0 and end_idx > start_idx:
        new_related_work = read_file('../paper_revisions/m7_related_work_enhanced.tex')
        # 保留section标题，替换内容
        lines = lines[:start_idx+1] + [new_related_work] + lines[end_idx:]
        main_content = '\n'.join(lines)
        write_file('main.tex', main_content)
        print(f'✓ 相关工作已替换（第{start_idx+1}行到第{end_idx}行）')
    else:
        print('✗ 未找到Related Work节')

elif step == 8:
    print('步骤8: 插入扩展性讨论到 §7 Discussion')
    insert_content = read_file('../paper_revisions/m5_proxy_scalability.tex')
    # 在 \section{Conclusion} 之前插入
    main_content, pos = insert_before_pattern(main_content, r'\section{Conclusion}', insert_content)
    if pos > 0:
        write_file('main.tex', main_content)
        print(f'✓ 扩展性讨论已插入到第{pos}行')
    else:
        print('✗ 未找到插入位置')

elif step == 9:
    print('步骤9: 插入兼容性讨论到 §7 Discussion')
    insert_content = read_file('../paper_revisions/m6_portability.tex')
    # 在 \section{Conclusion} 之前插入
    main_content, pos = insert_before_pattern(main_content, r'\section{Conclusion}', insert_content)
    if pos > 0:
        write_file('main.tex', main_content)
        print(f'✓ 兼容性讨论已插入到第{pos}行')
    else:
        print('✗ 未找到插入位置')

else:
    print(f'未知步骤: {step}')
    sys.exit(1)

print('完成！')
