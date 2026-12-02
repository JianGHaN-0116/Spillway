"""Threshold frontier of the two detection baselines.

For each baseline setting, report what the operator actually gets: how much
legitimate traffic survives (SQR), how much of it is shed wrongly (FPR), how
much of the attack is mitigated (DR) and what the cheap class pays in tail
latency.  A frontier is only interesting if some setting comes close to the
proposed point on *all* of these at once.
"""
import csv

rows = list(csv.DictReader(open("/root/dasfaa/results/summary.csv")))
by = {r["run"]: r for r in rows}


def show(title, names):
    print("\n=== %s ===" % title)
    print("%-26s %6s %6s %6s %9s %9s %8s" %
          ("setting", "DR", "FPR", "SQR", "cheapP99", "costlySQR", "cpu"))
    for n in names:
        r = by.get(n)
        if not r:
            print("%-26s <missing>" % n)
            continue
        print("%-26s %6.3f %6.3f %6.3f %9.1f %9.3f %8.3f" %
              (n.replace("__", " / "), float(r["DR"]), float(r["FPR"]),
               float(r["SQR"]), float(r["cheap_P99"]),
               float(r["costly_SQR"]), float(r["cpu"])))


show("E10 adaptive - QPS limit sweep",
     ["E10_adaptive__qps_q%d" % v for v in (5, 8, 10, 30, 60, 120, 240)] +
     ["E10_adaptive__qps"])
show("E10 adaptive - anomaly (IF) threshold sweep",
     ["E10_adaptive__anomaly_a%02d" % v for v in (15, 30, 45, 60, 75)] +
     ["E10_adaptive__anomaly"])
show("E10 adaptive - proposed (reference)",
     ["E10_adaptive__proposed"])
show("E4 low-cost flood - QPS limit sweep",
     ["E4_lowcost__qps_q%d" % v for v in (5, 8, 10, 30, 60, 120, 240)] +
     ["E4_lowcost__qps"])
show("E4 low-cost flood - proposed (reference)",
     ["E4_lowcost__proposed"])
