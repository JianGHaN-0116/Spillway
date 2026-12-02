import json, os, statistics
RAW = "/root/dasfaa/results/raw"
for name in ("E7_repeat__proposed_repro", "E7_repeat__proposed",
             "E4_lowcost__proposed", "E1_oltp__proposed"):
    p = os.path.join(RAW, "proxy_%s.json" % name)
    if not os.path.exists(p):
        print(name, "missing"); continue
    d = json.load(open(p))
    s = [x for x in d.get("series", []) if 35 <= x["t"] <= 90]
    arr = d["n_arrive"]
    dec = d["decide_ms"]
    print("=====", name)
    print("  n_arrive=%d  decide_total=%.0fms  per_query=%.3fms" % (arr, dec, dec / max(1, arr)))
    print("  n_parse=%s n_explain=%s explain_ms=%.0f anom_ms=%.0f n_admit=%s n_rej_depth=%s" % (
        d.get("n_parse"), d.get("n_explain"), d.get("explain_ms", 0) or 0,
        d.get("anom_ms", 0) or 0, d.get("n_admit"), d.get("n_rej_depth")))
    if s:
        print("  load mean=%.3f max=%.3f | inflight mean=%.2f | tps mean=%.0f | qH mean=%.0f | qM mean=%.0f" % (
            statistics.mean(x["load"] for x in s), max(x["load"] for x in s),
            statistics.mean(x["inflight"] for x in s), statistics.mean(x["tps"] for x in s),
            statistics.mean(x["q_h"] for x in s), statistics.mean(x["q_m"] for x in s)))
