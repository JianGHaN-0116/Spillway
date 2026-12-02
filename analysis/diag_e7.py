import glob, json, os, statistics, collections

RAW = "/root/dasfaa/results/raw"
NAME = "E7_repeat__proposed"

mp = os.path.join(RAW, NAME + ".meta.json")
warmup = 30.0
if os.path.exists(mp):
    m = json.load(open(mp))
    warmup = m.get("warmup", 30.0)
    print("meta:", m)

recs = []
for f in sorted(glob.glob(os.path.join(RAW, NAME + ".c*.jsonl"))):
    for i, line in enumerate(open(f)):
        if i == 0 and '"meta"' in line:
            continue
        try:
            recs.append(json.loads(line))
        except Exception:
            pass

t0 = min(r["t_send"] for r in recs)
lo, hi = t0 + warmup, t0 + 90.0
w = [r for r in recs if lo <= r["t_send"] <= hi and "atk" in r]
leg = [r for r in w if not r["atk"]]
atk = [r for r in w if r["atk"]]
print(f"window [{warmup},90]s  legit={len(leg)} attack={len(atk)}")

def dist(rs, key):
    return collections.Counter(r[key] for r in rs)

lrej = [r for r in leg if r["status"] == "rejected"]
lok = [r for r in leg if r["status"] == "ok"]
lto = [r for r in leg if r["status"] == "timeout"]
print(f"legit ok={len(lok)} rejected={len(lrej)} timeout={len(lto)}")
print("queue of REJECTED legit :", dist(lrej, "queue"))
print("queue of OK legit       :", dist(lok, "queue"))
print("cls   of REJECTED legit :", dist(lrej, "cls"))
print("tpl of REJECTED legit   :", dist(lrej, "tpl"))
print("risk  rejected legit  mean=%.3f median=%.3f min=%.3f max=%.3f" % (
    statistics.mean(r["risk"] for r in lrej),
    statistics.median(r["risk"] for r in lrej),
    min(r["risk"] for r in lrej), max(r["risk"] for r in lrej)))
print("risk  ok legit        mean=%.3f median=%.3f" % (
    statistics.mean(r["risk"] for r in lok), statistics.median(r["risk"] for r in lok)))

print("attack queue dist:", dist(atk, "queue"))
arej = [r for r in atk if r["status"] == "rejected"]
print("attack rejected:", len(arej), "of", len(atk))

# per 5s buckets: legit rejection rate
buck = collections.defaultdict(lambda: [0, 0])
for r in leg:
    b = int((r["t_send"] - t0) // 5) * 5
    buck[b][0] += 1
    if r["status"] != "ok":
        buck[b][1] += 1
print("5s bucket: t  n_legit  n_rejected  frac")
for b in sorted(buck):
    n, k = buck[b]
    print(f"  {b:>3}s {n:>6} {k:>6}  {k/max(1,n):.3f}")

# distinct risk values of rejected legit (are they all identical => single cause?)
print("distinct risk values among rejected legit:", len(set(round(r["risk"], 4) for r in lrej)))
print("uid dist of rejected legit:", dist(lrej, "uid").most_common(5))
