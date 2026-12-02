import re

def read_file(path):
    with open(path, 'r', encoding='utf-8') as f:
        return f.read()

def write_file(path, content):
    with open(path, 'w', encoding='utf-8') as f:
        f.write(content)

# 读取主文件
main_content = read_file('main.tex')

# 1. 集成m1_example.tex - 在Risk Fusion后
if 'ex:trust_queue' not in main_content:
    print('集成数值示例...')
    example = read_file('../paper_revisions/m1_example.tex')
    # 找到Risk Fusion subsection结束的位置
    pattern = r'(\subsection\{Risk Fusion\}[^\]*(?:\[^s][^\n]*\n)*)'
    match = re.search(pattern, main_content)
    if match:
        pos = match.end()
        main_content = main_content[:pos] + '\n\n' + example + '\n\n' + main_content[pos:]
        print('✓ 数值示例已插入')
    else:
        print('✗ 未找到Risk Fusion位置')
else:
    print('⚠ 数值示例已存在')

# 2. 集成m2_execution_order.tex - 在Feedback Control后
if 'subsec:execution_order' not in main_content:
    print('集成执行语义...')
    exec_order = read_file('../paper_revisions/m2_execution_order.tex')
    pattern = r'(\subsection\{Feedback Control\}[^\]*(?:\[^s][^\n]*\n)*)'
    match = re.search(pattern, main_content)
    if match:
        pos = match.end()
        main_content = main_content[:pos] + '\n\n' + exec_order + '\n\n' + main_content[pos:]
        print('✓ 执行语义已插入')
    else:
        print('✗ 未找到Feedback Control位置')
else:
    print('⚠ 执行语义已存在')

# 3. 集成m3_hardware_details.tex - 在Evaluation section开头
if 'para:hardware' not in main_content:
    print('集成硬件配置...')
    hardware = read_file('../paper_revisions/m3_hardware_details.tex')
    pattern = r'(\section\{Evaluation\}\s*\n)'
    match = re.search(pattern, main_content)
    if match:
        pos = match.end()
        main_content = main_content[:pos] + '\n' + hardware + '\n\n' + main_content[pos:]
        print('✓ 硬件配置已插入')
    else:
        print('✗ 未找到Evaluation section')
else:
    print('⚠ 硬件配置已存在')

write_file('main.tex', main_content)
print('\n前3个集成完成，继续第二批...')
