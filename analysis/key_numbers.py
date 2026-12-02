#!/usr/bin/env python3
"""Print the headline numbers of the evaluation for the paper macros."""
import csv
import os

RES = "/root/dasfaa/results"


def load(path=None):
    rows = []
    with open(path or os.path.join(RES, "summary.csv")) as f:
        for r in csv.DictReader(f):
            for k in list(r):
                try:
                    r[k] = float(r[k])
                except (TypeError, ValueError):
                    pass
            sc, _, rest = r["run"].partition("__")
            import re
            m = re.match(r"^(.*?)_([a-z]\d{2,4})$", rest)
            meth, tag = (m.group(1), m.group(2)) if m else (rest, "")
            r["scenario"], r["method"], r["tag"] = sc, meth, tag
            rows.append(r)
    return rows


def g(rows, sc, meth, key):
    v = [r[key] for r in rows if r["scenario"] == sc and r["method"] == meth
         and not r["tag"]]
    return sum(v) / len(v) if v else None


def main():
    rows = load()
    if not rows:
        print("no data")
        return
    scen = sorted({r["scenario"] for r in rows})
    print("%-14s %-12s %6s %6s %6s %6s %8s %8s %6s" %
          ("scenario", "method", "DR", "FPR", "SQR", "F1",
           "cheapP99", "costlyP99", "cpu"))
    for s in scen:
        for m in ("none", "qps", "anomaly", "autoencoder", "cost", "proposed"):
            if g(rows, s, m, "SQR") is None:
                continue
            print("%-14s %-12s %6.3f %6.4f %6.3f %6.3f %8.0f %8.0f %6.2f" % (
                s, m, g(rows, s, m, "DR") or 0, g(rows, s, m, "FPR") or 0,
                g(rows, s, m, "SQR") or 0, g(rows, s, m, "f1") or 0,
                g(rows, s, m, "cheap_P99") or 0,
                g(rows, s, m, "costly_P99") or 0, g(rows, s, m, "cpu") or 0))

    # headline macro suggestions
    print("\n--- headline (E8 mixed) ---")
    for m in ("none", "qps", "anomaly", "cost", "proposed"):
        print("  %-10s DR=%.3f FPR=%.4f SQR=%.3f cheapP99=%.0f costlyP99=%.0f "
              "costlySQR=%.3f" % (
                  m, g(rows, "E8_mixed", m, "DR") or 0,
                  g(rows, "E8_mixed", m, "FPR") or 0,
                  g(rows, "E8_mixed", m, "SQR") or 0,
                  g(rows, "E8_mixed", m, "cheap_P99") or 0,
                  g(rows, "E8_mixed", m, "costly_P99") or 0,
                  g(rows, "E8_mixed", m, "costly_SQR") or 0))

    # RQ1: spearman between cost and latency
    import json
    pj = os.path.join(RES, "template_probe.json")
    if os.path.exists(pj):
        d = json.load(open(pj))
        xs = [r["cost"] for r in d]
        ys = [r["lat_ms"] for r in d if r["lat_ms"] > 0]
        xs = [r["cost"] for r in d if r["lat_ms"] > 0]
        n = len(xs)

        def rank(v):
            idx = sorted(range(len(v)), key=lambda i: v[i])
            r = [0.0] * len(v)
            for i, j in enumerate(idx):
                r[j] = float(i)
            return r
        rx, ry = rank(xs), rank(ys)
        mx, my = sum(rx) / n, sum(ry) / n
        cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
        vx = sum((a - mx) ** 2 for a in rx) ** 0.5
        vy = sum((b - my) ** 2 for b in ry) ** 0.5
        print("\nRQ1 spearman cost vs latency = %.3f (n=%d)" % (cov / (vx * vy), n))

    # overhead
    oh = [r for r in rows if r["scenario"] == "OH1"]
    if len(oh) >= 2:
        base = [r for r in oh if r["method"] == "passthrough"]
        full = [r for r in oh if r["method"] == "proposed"]
        if base and full:
            b, p = base[0]["legit_goodput"], full[0]["legit_goodput"]
            print("RQ7 overhead: passthrough=%.1f proposed=%.1f -> %.1f%%"
                  % (b, p, 100 * (1 - p / b)))
            print("RQ7 decide ms/query: see proxy_OH1__proposed.json")


if __name__ == "__main__":
    main()
