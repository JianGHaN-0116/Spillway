#!/usr/bin/env python3

with open('main.tex', 'r', encoding='utf-8') as f:
    content = f.read()

# 移除中文注释
lines = content.split('\n')
new_lines = []
for line in lines:
    # 跳过包含中文的注释行
    if line.strip().startswith('%') and any('一' <= c <= '鿿' for c in line):
        continue
    new_lines.append(line)

content = '\n'.join(new_lines)

# 修复被破坏的百分比数字
content = content.replace('$\sim5\%', '$\sim85\%')
content = content.replace('$\sim0\%', '$\sim60\%')

# 修复引号
content = content.replace('detection\'\'', 'detection\'\'')

with open('main.tex', 'w', encoding='utf-8') as f:
    f.write(content)

print('✓ 编码问题和数字已修复')
