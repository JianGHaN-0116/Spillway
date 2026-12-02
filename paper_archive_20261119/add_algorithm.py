with open('main.tex', 'r') as f:
    lines = f.readlines()

# 找到enumitem包的位置，在其后添加algorithm相关包
for i, line in enumerate(lines):
    if r'\usepackage{enumitem}' in line:
        # 检查是否已有algorithm包
        has_algo = any('algorithm' in l for l in lines[i:i+5])
        if not has_algo:
            lines.insert(i+1, r'\usepackage{algorithm}' + '\n')
            lines.insert(i+2, r'\usepackage{algorithmic}' + '\n')
        break

with open('main.tex', 'w') as f:
    f.writelines(lines)

print('✓ algorithm包已添加')
