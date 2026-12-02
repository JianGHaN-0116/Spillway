"""Two numbers the paper defines but does not yet report.

(a) AUC of the risk score per attack scenario: the detector's separability
    independent of where the queue thresholds sit.
(b) LQP -- the objective of Eq. (1), SQR x (P99 attack-free / P99 under
    attack) -- computed per legitimate class, with the attack-free reference
    taken from the matching attack-free scenario (E1 for the transactional
    class, E2 for the analytical class).
"""
import csv, glob, json, os, statistics, collections, sys

RAW = "/root/dasfaa/results/raw"
RES = "/root/dasfaa/results"


def auc(pairs):
    """pairs: list of (score, label1).  Ties get their average rank."""
    pos = [s for s, y in pairs if y]
    neg = [s for s, y in pairs if not y]
    if not pos or not neg:
        return None
    vals = sorted(s for s, _ in pairs)
    # average rank per distinct value (ties matter: the risk score is heavily
    # quantised, so index-based ranks would be meaningless)
    rank = {}
    i = 0
    n = len(vals)
    while i < n:
        j = i
        while j + 1 < n and vals[j + 1] == vals[i]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        rank[vals[i]] = avg
        i = j + 1
    rp = sum(rank[s] for s in pos)
    n_p, n_n = len(pos), len(neg)
    return (rp - n_p * (n_p + 1) / 2.0) / (n_p * n_n)


def load(name, lo, hi):
    recs = []
    for f in sorted(glob.glob(os.path.join(RAW, name + ".c*.jsonl"))):
        for i, line in enumerate(open(f)):
            if i == 0 and '"meta"' in line:
                continue
            try:
                recs.append(json.loads(line))
            except Exception:
                pass
    if not recs:
        return []
    t0 = min(r["t_send"] for r in recs)
    return [r for r in recs if t0 + lo <= r["t_send"] <= t0 + hi
            and "atk" in r]


def cls(r):
    t = str(r.get("tpl", ""))
    return "cheap" if t.startswith("oltp_") else (
        "expensive" if t.startswith("olap_") else "other")


SCEN = ["E4_lowcost", "E5_highcost", "E6_slow", "E7_repeat", "E8_mixed",
        "E9_burst_atk", "E10_adaptive"]

print("=== (a) AUC of the risk score (proposed), window [30,90] ===")
for s in SCEN:
    w = load(s + "__proposed", 30, 90)
    if not w:
        print("  %-14s <no data>" % s)
        continue
    pairs = [(r.get("risk", 0.0), r["atk"]) for r in w
             if r.get("trust", -1) >= 0]
    a = auc(pairs)
    n_atk = sum(1 for _, y in pairs if y)
    print("  %-14s AUC=%.3f  (n=%d, %d attack)" % (s, a, len(pairs), n_atk))

print("\n=== (b) LQP = SQR x (P99 attack-free / P99 under attack) ===")
rows = {r["run"]: r for r in csv.DictReader(open(os.path.join(RES, "summary.csv")))}
base_cheap = float(rows["E1_oltp__proposed"]["cheap_P99"])
base_exp = float(rows["E2_olap__proposed"]["costly_P99"])
print("  attack-free references: cheap %.0f ms (E1), expensive %.0f ms (E2)"
      % (base_cheap, base_exp))
meths = ["none", "qps", "anomaly", "autoencoder", "cost", "proposed"]
for m in meths:
    lqps = []
    for s in SCEN:
        r = rows.get("%s__%s" % (s, m))
        if not r:
            continue
        sqr = float(r["cheap_SQR"])
        p99 = max(1.0, float(r["cheap_P99"]))
        lqps.append(sqr * (base_cheap / p99))
    if lqps:
        print("  %-12s cheap-class LQP mean=%.3f  min=%.3f" %
              (m, sum(lqps) / len(lqps), min(lqps)))
for m in meths:
    lqps = []
    for s in SCEN:
        r = rows.get("%s__%s" % (s, m))
        if not r or float(r["costly_SQR"]) == 0 and float(r["costly_P99"]) == 0:
            continue
        sqr = float(r["costly_SQR"])
        p99 = max(1.0, float(r["costly_P99"]))
        lqps.append(sqr * (base_exp / p99))
    if lqps:
        print("  %-12s expensive-class LQP mean=%.3f  min=%.3f" %
              (m, sum(lqps) / len(lqps), min(lqps)))
