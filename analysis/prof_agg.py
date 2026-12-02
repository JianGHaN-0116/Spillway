"""Aggregate a py-spy raw profile into hot leaves / hot subtrees."""
import collections, sys

path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/prof.txt"
leaves = collections.Counter()
tops = collections.Counter()
total = 0
for line in open(path):
    line = line.rstrip("\n")
    if not line or line.startswith("#"):
        continue
    parts = line.rsplit(" ", 1)
    if len(parts) != 2:
        continue
    stack, cnt = parts[0], parts[1]
    try:
        n = int(cnt)
    except ValueError:
        continue
    frames = [f.strip() for f in stack.split(";") if f.strip()]
    if not frames:
        continue
    total += n
    leaves["|".join(frames[-2:])] += n
    for f in frames:
        if f.startswith(("dbdefense", "asyncio", "psycopg2", "traffic")):
            tops[f.split()[0]] += n
            break

print("total samples:", total)
print("\n-- hottest leaves (last two frames) --")
for k, v in leaves.most_common(25):
    print("%6d  %5.1f%%  %s" % (v, 100.0 * v / max(1, total), k))
print("\n-- samples by root area --")
for k, v in tops.most_common(15):
    print("%6d  %5.1f%%  %s" % (v, 100.0 * v / max(1, total), k))
