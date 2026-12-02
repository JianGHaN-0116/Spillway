import glob, json, os, statistics, collections

RAW = "/root/dasfaa/results/raw"

def load(name):
    recs = []
    for f in sorted(glob.glob(os.path.join(RAW, name + ".c*.jsonl"))):
        for i, line in enumerate(open(f)):
            if i == 0 and '"meta"' in line:
                continue
            try:
                recs.append(json.loads(line))
            except Exception:
                pass
    return recs

def band(r):
    x = r["risk"]
    return "H(<.35)" if x < 0.35 else ("M(.35-.65)" if x < 0.65 else "L(>=.65)")

for NAME in ("E7_repeat__proposed",):
    recs = load(NAME)
    t0 = min(r["t_send"] for r in recs)
    w = [r for r in recs if t0 + 30 <= r["t_send"] <= t0 + 90 and "atk" in r]
    leg = [r for r in w if not r["atk"]]
    atk = [r for r in w if r["atk"]]
    print("=====", NAME, "legit", len(leg), "atk", len(atk))

    tab = collections.defaultdict(collections.Counter)
    for r in leg:
        tab[band(r)][r["status"]] += 1
    print("legit: band x status")
    for b in sorted(tab):
        print("  ", b, dict(tab[b]))

    # who was in queue M / L and their dwell time
    for q in ("H", "M", "L"):
        sub = [r for r in leg if r.get("queue") == q]
        if sub:
            lat = [r["e2e_ms"] for r in sub]
            print(f"legit enqueued to {q}: n={len(sub)} P50={statistics.median(lat):.1f}ms P99={sorted(lat)[int(0.99*(len(lat)-1))]:.1f}ms")

    # ok legit risk distribution vs rejected
    lok = [r for r in leg if r["status"] == "ok"]
    lrej = [r for r in leg if r["status"] == "rejected"]
    def q(v, p):
        v = sorted(v); return v[min(len(v)-1, int(round(p*(len(v)-1))))]
    for lbl, sub in (("ok", lok), ("rej", lrej)):
        rs = [r["risk"] for r in sub]
        cs = [r["cost"] for r in sub]
        print(f"  {lbl}: risk P10={q(rs,.1):.3f} P50={q(rs,.5):.3f} P90={q(rs,.9):.3f} | cost P50={q(cs,.5):.2f} P90={q(cs,.9):.2f}")

    # per-bucket: legit by band and status
    print("5s buckets: [bucket] Hok Hrej Mok Mrej Lok Lrej")
    buck = collections.defaultdict(collections.Counter)
    for r in leg:
        b = int((r["t_send"] - t0) // 5) * 5
        buck[b][band(r) + ":" + ("ok" if r["status"] == "ok" else "rej")] += 1
    for b in sorted(buck):
        c = buck[b]
        print(f"  {b:>3}s " + " ".join(f"{k}={c[k]}" for k in
              ("H(<.35):ok","H(<.35):rej","M(.35-.65):ok","M(.35-.65):rej","L(>=.65):ok","L(>=.65):rej") if c[k]))

# attack: which bands, and their dwell
for NAME in ("E7_repeat__proposed",):
    recs = load(NAME)
    t0 = min(r["t_send"] for r in recs)
    atk = [r for r in recs if t0 + 30 <= r["t_send"] <= t0 + 90 and r.get("atk")]
    print("attack bands:", collections.Counter(band(r) for r in atk))
    for q in ("H", "M", "L"):
        sub = [r for r in atk if r.get("queue") == q]
        if sub:
            lat = [r["e2e_ms"] for r in sub]
            print(f"attack enqueued to {q}: n={len(sub)} P50={statistics.median(lat):.1f}ms P99={sorted(lat)[int(0.99*(len(lat)-1))]:.1f}ms")

pj = os.path.join(RAW, "proxy_E7_repeat__proposed.json")
if os.path.exists(pj):
    d = json.load(open(pj))
    s = d.get("series", [])
    if s:
        print("proxy series keys:", sorted(s[0].keys()))
        print("last snapshot:", {k: v for k, v in s[-1].items()})
