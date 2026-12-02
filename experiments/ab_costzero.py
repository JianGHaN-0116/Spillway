import sys, time, subprocess, csv
sys.path.insert(0, "/root/dasfaa")
from experiments.run_experiment import run_one

jobs = [("E6_slow","proposed"),("E6_slow","anomaly"),
        ("E8_mixed","proposed"),("E8_mixed","anomaly")]
for sc, m in jobs:
    t=time.time(); n=run_one(sc, m, duration=90, seed=1)
    print("[ab] %s done in %.0fs"%(n, time.time()-t), flush=True)
    time.sleep(4)
subprocess.run(["./venv/bin/python","analysis/aggregate.py"])

ref = {  # 参考值: (原版无修复, 全额cost记账版)
 ("E6_slow","proposed"):  ((0.769,0.0025),(0.474,0.0336)),
 ("E6_slow","anomaly"):   ((1.000,1.0000),(0.832,0.0180)),
 ("E8_mixed","proposed"): ((0.963,0.0022),(0.976,0.3134)),
 ("E8_mixed","anomaly"):  ((1.000,1.0000),(1.000,0.0150)),
}
cur={}
for r in csv.DictReader(open("results/summary.csv")):
    if "__" in r["run"]:
        sc,m=r["run"].split("__")
        cur[(sc,m)]=(float(r["DR"]),float(r["FPR"]),float(r["SQR"]))
print()
print("%-9s %-10s %-18s %-18s %-18s"%("scenario","method","原版(无修复)","全额cost记账","cost=0(本次)"))
for k in jobs:
    a,b = ref[k]; c = cur.get(k)
    cs = ("%.3f/%.4f/%.3f"%c) if c else "-"
    print("%-9s %-10s %-18s %-18s %-18s"%(k[0],k[1],
        "%.3f/%.4f"%a, "%.3f/%.4f"%b, "%.3f/%.4f/%.3f"%c))
