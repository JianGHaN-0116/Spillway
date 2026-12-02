def read_file(path):
    with open(path, 'r', encoding='utf-8') as f:
        return f.read()

def write_file(path, content):
    with open(path, 'w', encoding='utf-8') as f:
        f.write(content)

main_content = read_file('main.tex')

# 1. 集成m1_example.tex
if 'ex:trust_queue' not in main_content:
    print('集成数值示例...')
    example = read_file('../paper_revisions/m1_example.tex')
    # 在Risk Fusion subsection后查找下一个subsection
    marker = '\subsection{Cost-Isolated Priority Scheduling}'
    if marker in main_content:
        main_content = main_content.replace(marker, example + '\n\n' + marker)
        print('✓ 数值示例已插入')
    else:
        print('✗ 未找到插入点')
else:
    print('⚠ 数值示例已存在')

# 2. 集成m2_execution_order.tex
if 'subsec:execution_order' not in main_content:
    print('集成执行语义...')
    exec_order = read_file('../paper_revisions/m2_execution_order.tex')
    # 在section 5前插入
    marker = '\section{Evaluation}'
    if marker in main_content:
        main_content = main_content.replace(marker, exec_order + '\n\n' + marker)
        print('✓ 执行语义已插入')
    else:
        print('✗ 未找到插入点')
else:
    print('⚠ 执行语义已存在')

# 3. 集成m3_hardware_details.tex - 在Evaluation section开头的subsection前
if 'para:hardware' not in main_content:
    print('集成硬件配置...')
    hardware = read_file('../paper_revisions/m3_hardware_details.tex')
    # 查找Evaluation section后的第一个subsection
    marker = '\subsection{Experimental Design}'
    if marker in main_content:
        main_content = main_content.replace(marker, hardware + '\n\n' + marker)
        print('✓ 硬件配置已插入')
    else:
        print('✗ 未找到插入点')
else:
    print('⚠ 硬件配置已存在')

write_file('main.tex', main_content)
print('\n第一批集成完成')
