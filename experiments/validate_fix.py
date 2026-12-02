import sys, time, subprocess, csv
sys.path.insert(0, "/root/dasfaa")
from experiments.run_experiment import run_one

# 先备份现有 E4 结论，便于和新结果对比
old = {}
for r in csv.DictReader(open("results/summary.csv")):
    if r["run"].startswith("E4_lowcost__"):
        m = r["run"].split("__")[1]
        if "_r" not in m:
            old[m] = (float(r["DR"]), float(r["FPR"]), float(r["SQR"]),
                      float(r["cheap_P99"]))

for m in ("anomaly", "autoencoder", "proposed", "cost", "qps"):
    t = time.time()
    n = run_one("E4_lowcost", m, duration=90, seed=1)
    print("[val] %s done in %.0fs" % (n, time.time() - t), flush=True)
    time.sleep(4)

subprocess.run(["./venv/bin/python", "analysis/aggregate.py"])
print()
print("%-12s %-24s %-24s" % ("method", "BEFORE (DR/FPR/SQR/P99)", "AFTER (DR/FPR/SQR/P99)"))
new = {}
for r in csv.DictReader(open("results/summary.csv")):
    if r["run"].startswith("E4_lowcost__"):
        m = r["run"].split("__")[1]
        if "_r" not in m:
            new[m] = (float(r["DR"]), float(r["FPR"]), float(r["SQR"]),
                      float(r["cheap_P99"]))
for m in ("none", "qps", "anomaly", "autoencoder", "cost", "proposed"):
    a = old.get(m); b = new.get(m)
    fa = ("%.3f/%.4f/%.3f/%.0f" % a) if a else "-"
    fb = ("%.3f/%.4f/%.3f/%.0f" % b) if b else "-"
    print("%-12s %-24s %-24s" % (m, fa, fb))
