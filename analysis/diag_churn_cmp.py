import csv
import json
import os

RES = "/root/dasfaa/results"
RAW = RES + "/raw"
rows = {r["run"]: r for r in csv.DictReader(open(RES + "/summary.csv"))}
names = ["E11_churn__none_novel", "E11_churn__proposed_nobudget",
         "E11_churn__proposed_budget", "E11_churn__proposed_novelty",
         "E11_churn__proposed_prefix", "E11_churn__none_prefix"]
print("%-32s %6s %6s %6s %9s %9s %8s" %
      ("run", "SQR", "FPR", "DR", "cheapP99", "costlySQR", "D"))
for n in names:
    r = rows.get(n)
    if not r:
        print("%-32s <missing>" % n)
        continue
    p = RAW + "/proxy_%s.json" % n
    d = json.load(open(p)) if os.path.exists(p) else {}
    print("%-32s %6.3f %6.3f %6.3f %9.1f %9.3f %8.2f" %
          (n.replace("E11_churn__", ""), float(r["SQR"]), float(r["FPR"]),
           float(r["DR"]), float(r["cheap_P99"]), float(r["costly_SQR"]),
           d.get("decide_ms", 0) / 1000.0 / 120.0))
    print("%34s planner: n_explain=%s (%.1f/s, %.2f s/s)  skipped=%s  "
          "novelty-rejects=%s  depth-rejects=%s" %
          ("", d.get("n_explain"), (d.get("n_explain") or 0) / 120.0,
           (d.get("explain_ms") or 0) / 1000.0 / 120.0,
           d.get("n_plan_skip"), d.get("n_novelty_reject"),
           d.get("n_rej_depth")))
