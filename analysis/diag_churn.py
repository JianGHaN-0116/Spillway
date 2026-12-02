import collections
import glob
import json

RAW = "/root/dasfaa/results/raw"
for name in ("E11_churn__proposed_prefix", "E11_churn__none_prefix"):
    p = RAW + "/proxy_%s.json" % name
    d = json.load(open(p))
    print("=== %s" % name)
    for k in ("n_arrive", "n_reject", "n_exec", "n_explain", "explain_ms",
              "decide_ms", "n_parse", "n_rej_depth"):
        print("   %-12s %s" % (k, d.get(k)))
    print("   n_explain/s = %.1f  explain busy = %.2f s/s"
          % (d["n_explain"] / 120.0, d["explain_ms"] / 1000.0 / 120.0))
    # distinct templates seen, and how many queries hit a repeated template
    tpl = collections.Counter()
    n = 0
    for f in sorted(glob.glob(RAW + "/%s.c*.jsonl" % name)):
        for i, line in enumerate(open(f)):
            if i == 0 and '"meta"' in line:
                continue
            try:
                r = json.loads(line)
            except Exception:
                continue
            t = r.get("tpl")
            if t is None:
                continue
            tpl[t] += 1
            n += 1
    print("   queries with a template id: %d, distinct templates: %d "
          "(novelty %.3f)" % (n, len(tpl), len(tpl) / max(1, n)))
    top = tpl.most_common(3)
    print("   most repeated templates:",
          [(t[:8], c) for t, c in top])
