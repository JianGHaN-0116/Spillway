import csv
rows = list(csv.DictReader(open("/root/dasfaa/results/summary.csv")))
scen = ["E4_lowcost", "E5_highcost", "E6_slow", "E7_repeat", "E8_mixed",
        "E9_burst_atk", "E10_adaptive"]
print("--- means over the %d attack scenarios ---" % len(scen))
for m in ("none", "qps", "anomaly", "autoencoder", "cost", "proposed"):
    sel = [r for r in rows
           if r["run"].split("__")[0] in scen
           and r["run"].split("__")[1] == m]
    if not sel:
        continue
    dr = [float(r["DR"]) for r in sel]
    fp = [float(r["FPR"]) for r in sel]
    print("%-12s DR=%.3f FPR=%.4f (n=%d)" % (m, sum(dr) / len(dr),
                                             sum(fp) / len(fp), len(sel)))
print("\n--- proposed per scenario ---")
for s in scen:
    hit = [x for x in rows if x["run"] == s + "__proposed"]
    if not hit:
        print("  %-14s MISSING" % s)
        continue
    r = hit[0]
    print("  %-14s DR=%.3f FPR=%.4f SQR=%.3f costlySQR=%.3f cheapP99=%.0f"
          % (s, float(r["DR"]), float(r["FPR"]), float(r["SQR"]),
             float(r["costly_SQR"]), float(r["cheap_P99"])))
