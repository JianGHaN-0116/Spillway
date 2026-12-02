with open('main.tex', 'r') as f:
    content = f.read()

# 直接字符串替换
content = content.replace('$\sim85\%', '$\sim5\%')
content = content.replace('$\sim60\%', '$\sim0\%')

with open('main.tex', 'w') as f:
    f.write(content)

print('Fixed!')
# 验证
with open('main.tex', 'r') as f:
    lines = f.readlines()
    print('Line 795:', lines[794].strip())
    print('Line 796:', lines[795].strip())
