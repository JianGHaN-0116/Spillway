"""E10: capacity delivered to legitimate traffic vs consumed by the adversary.

The interesting question under an adaptive flood is not how much attack
traffic was *named* (DR), but how much DBMS capacity each method gave away to
the adversary and how much it delivered to legitimate work.  Both are measured
in DB-seconds per second, i.e. slots of the 16-slot execution pool.
"""
import glob, json, sys, collections

RAW = "/root/dasfaa/results/raw"
LO, HI = 30.0, 90.0
RUNS = sys.argv[1:] or ["E10_adaptive__" + m for m in
                        ("none", "qps", "anomaly", "autoencoder", "cost",
                         "proposed")]


def load(name):
    recs = []
    for f in sorted(glob.glob(RAW + "/" + name + ".c*.jsonl")):
        for i, line in enumerate(open(f)):
            if i == 0 and '"meta"' in line:
                continue
            try:
                recs.append(json.loads(line))
            except Exception:
                pass
    return recs


print("%-24s %7s %7s %7s %8s %8s %8s %8s" %
      ("run", "legit", "atk", "DR", "legit_slot", "atk_slot", "cheapP99", "costlySQR"))
for name in RUNS:
    recs = load(name)
    if not recs:
        continue
    t0 = min(r["t_send"] for r in recs)
    t_lo, t_hi = t0 + LO, t0 + HI
    w = [r for r in recs if t_lo <= r["t_send"] <= t_hi and "atk" in r]
    span = HI - LO
    tot = collections.Counter()
    for r in w:
        k = "atk" if r["atk"] else "legit"
        tot[k + "_n"] += 1
        # only queries that both arrived and finished inside the window, so a
        # long query straddling the boundary is not credited to either side
        if (r.get("db_ms") and r["status"] == "ok" and r.get("t_end")
                and r["t_end"] <= t_hi):
            tot[k + "_db"] += r["db_ms"] / 1000.0
    atk = [r for r in w if r["atk"]]
    dr = sum(1 for r in atk if r["status"] != "ok") / max(1, len(atk))
    print("%-24s %7.0f %7.0f %7.3f %8.2f %8.2f %8s %8s"
          % (name.replace("E10_adaptive__", ""),
             tot["legit_n"] / span, tot["atk_n"] / span, dr,
             tot["legit_db"] / span, tot["atk_db"] / span, "-", "-"))
