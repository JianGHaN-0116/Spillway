import json, os, statistics

RAW = "/root/dasfaa/results/raw"

def stats(name, lo=30, hi=90):
    p = os.path.join(RAW, "proxy_%s.json" % name)
    if not os.path.exists(p):
        print(name, "no proxy json")
        return
    s = [x for x in json.load(open(p)).get("series", []) if lo <= x["t"] <= hi]
    if not s:
        print(name, "empty")
        return
    print("=====", name, f"n={len(s)}")
    for k in ("cpu", "mem", "active_conn", "inflight", "inflight_H", "inflight_M", "inflight_L",
              "q_h", "q_m", "q_l", "rate_l", "load", "tps"):
        v = [x.get(k, 0.0) for x in s]
        print(f"  {k:>12}: mean={statistics.mean(v):9.3f}  max={max(v):9.3f}")
    print("  --- cpu timeline (every 5s) ---")
    tl = [(x["t"], x["cpu"], x["active_conn"], x.get("q_h"), x.get("q_m"), x.get("q_l"),
           x.get("inflight_H"), x.get("inflight_M"), x.get("inflight_L"), x.get("rate_l")) for x in s]
    for i in range(0, len(tl), 5):
        t, cpu, conn, qh, qm, ql, ih, im, il, rl = tl[i]
        print(f"    t={t:6.1f} cpu={cpu:.2f} conn={conn:5.1f} qH={qh:5d} qM={qm:5d} qL={ql:4d} "
              f"iH={ih:2d} iM={im:2d} iL={il:2d} rate_l={rl:7.0f}")

for n in ("E7_repeat__proposed", "E4_lowcost__proposed"):
    stats(n)
