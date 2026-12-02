import re
import sys

path = sys.argv[1] if len(sys.argv) > 1 else "paper/main.tex"
t = open(path, encoding="utf-8").read()
m = re.search(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", t, re.S)
a = m.group(1)
a = re.sub(r"\\keywords.*", "", a, flags=re.S)
a = re.sub(r"\\[a-zA-Z]+\*?(\[[^\]]*\])?(\{[^{}]*\})?", " ", a)
a = a.replace("~", " ").replace("---", " ").replace("--", " ")
words = [w for w in a.split() if re.search(r"[A-Za-z0-9]", w)]
print("abstract words =", len(words))
