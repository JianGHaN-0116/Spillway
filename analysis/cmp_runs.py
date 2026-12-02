import sys
sys.path.insert(0, "analysis")
from aggregate import analyze

NAMES = sys.argv[1:] or [
    "E7_repeat__proposed", "E7_repeat__proposed_repro", "E7_repeat__proposed_fix1",
]
keys = ("n_legit", "legit_ok", "legit_rej", "legit_to", "SQR", "FPR", "DR",
        "cheap_SQR", "cheap_P99", "costly_SQR", "costly_P99", "P99")
print("%-34s" % "run" + "".join("%12s" % k for k in keys))
for n in NAMES:
    m = analyze(n)
    if not m:
        print("%-34s  <no data>" % n)
        continue
    row = "%-34s" % n
    for k in keys:
        v = m.get(k, 0.0)
        row += ("%12.4f" % v) if isinstance(v, float) else ("%12s" % v)
    print(row)
