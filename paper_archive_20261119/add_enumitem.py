with open('main.tex', 'r') as f:
    lines = f.readlines()

# 找到hyperref包的位置，在其后添加enumitem
for i, line in enumerate(lines):
    if 'usepackage[hidelinks]{hyperref}' in line:
        # 检查下一行是否已经有enumitem
        if i+1 < len(lines) and 'enumitem' not in lines[i+1]:
            lines.insert(i+1, r'\usepackage{enumitem}' + '\n')
        elif i+1 < len(lines) and 'enumitem' in lines[i+1]:
            # 修复已存在但格式错误的行
            lines[i+1] = r'\usepackage{enumitem}' + '\n'
        break

with open('main.tex', 'w') as f:
    f.writelines(lines)

print('✓ enumitem包已添加')
