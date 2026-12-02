import sys, time, subprocess, csv
sys.path.insert(0,"/root/dasfaa")
from experiments.run_experiment import run_one
for sc in ("E6_slow","E8_mixed"):
    t=time.time(); n=run_one(sc,"proposed",duration=90,seed=1)
    print("[orig] %s done in %.0fs"%(n,time.time()-t), flush=True)
    time.sleep(4)
subprocess.run(["./venv/bin/python","analysis/aggregate.py"])
ref={("E6_slow","proposed"):(0.769,0.0025),("E8_mixed","proposed"):(0.963,0.0022)}
cur={}
for r in csv.DictReader(open("results/summary.csv")):
    if "__" in r["run"]:
        s,m=r["run"].split("__"); cur[(s,m)]=(float(r["DR"]),float(r["FPR"]),float(r["SQR"]))
print()
print("%-9s %-10s %-16s %-20s"%("scenario","method","首轮(原版)","现在(原版代码复跑)"))
for k in ref:
    a=ref[k]; c=cur.get(k)
    print("%-9s %-10s %-16s %-20s"%(k[0],k[1],"%.3f/%.4f"%a,
        ("%.3f/%.4f/%.3f"%c) if c else "-"))
