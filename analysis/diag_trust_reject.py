#!/usr/bin/env python3
"""Ablation behind the first contribution: trust updated on *rejected* traffic.

Compares a run of the shipped ordering (trust updated on every arrival) with
`wo_trust_on_reject` (trust updated only when a query is admitted -- the
pre-fix design) on the same scenario.

What the pathology predicts, and what this prints:

  * the flood's identities keep a *high* trust when their traffic is rejected,
    so the per-identity allowance A_u = A_min + (A_max - A_min) T_u^2 never
    closes and the flood keeps getting admitted;
  * therefore the admitted attack volume is higher and the legitimate tail is
    worse -- the better the defence blocks, the less it learns.

Usage:  venv/bin/python analysis/diag_trust_reject.py RUN_A RUN_B
        (RUN_A = shipped ordering, RUN_B = wo_trust_on_reject)
"""
import glob
import json
import os
import statistics
import sys

RAW = "/root/dasfaa/results/raw"
A_MIN, A_MAX = 8.0, 20.0          # q/s, per identity, in the M/L bands


def allowance(trust):
    t = min(1.0, max(0.0, trust))
    return A_MIN + (A_MAX - A_MIN) * t * t


def load(name):
    recs, warmup = [], 15.0
    mp = os.path.join(RAW, "%s.meta.json" % name)
    if os.path.exists(mp):
        warmup = json.load(open(mp)).get("warmup", 30.0)
    for f in sorted(glob.glob(os.path.join(RAW, name + ".c*.jsonl"))):
        with open(f) as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                if "meta" in r and "t_send" not in r:
                    continue
                recs.append(r)
    return recs, warmup


def summarise(name, lo=None, hi=None):
    recs, warmup = load(name)
    if not recs:
        return None
    t0 = min(r["t_send"] for r in recs)
    lo = t0 + warmup if lo is None else lo
    hi = t0 + 90.0 if hi is None else hi
    w = [r for r in recs if lo <= r["t_send"] <= hi]
    leg = [r for r in w if not r.get("atk")]
    atk = [r for r in w if r.get("atk")]

    def ok(rs):
        return [r for r in rs if r.get("status") == "ok"]

    def rej(rs):
        return [r for r in rs if r.get("status") in ("rejected", "timeout")]

    lok, aok = ok(leg), ok(atk)
    span = max(1e-6, hi - lo)
    # trust of the *attack* identities, as the proxy reported it per query
    t_atk = [r["trust"] for r in atk if isinstance(r.get("trust"), (int, float))
             and r["trust"] >= 0]
    t_leg = [r["trust"] for r in leg if isinstance(r.get("trust"), (int, float))
             and r["trust"] >= 0]
    lats = sorted(r["e2e_ms"] for r in lok)
    p99 = lats[min(len(lats) - 1, int(round(0.99 * (len(lats) - 1))))] if lats else 0.0
    return {
        "name": name,
        "n_atk": len(atk), "atk_ok": len(aok), "atk_offered_qps": len(atk) / span,
        "atk_ok_qps": len(aok) / span,
        "DR": len(rej(atk)) / len(atk) if atk else 0.0,
        "trust_atk_mean": statistics.mean(t_atk) if t_atk else -1.0,
        "trust_atk_med": statistics.median(t_atk) if t_atk else -1.0,
        "allowance_qps_per_id": allowance(statistics.median(t_atk)) if t_atk else -1.0,
        "trust_atk_zero_frac": (sum(1 for x in t_atk if x < 0.05) / len(t_atk))
        if t_atk else -1.0,
        "trust_leg_med": statistics.median(t_leg) if t_leg else -1.0,
        "leg_SQR": len(lok) / len(leg) if leg else 0.0,
        "leg_P99": p99, "leg_ok": len(lok),
        "leg_rej": len(rej(leg)),
    }


def timeline(name, step=2.5, t_from=25.0, until=70.0):
    """Median attack-identity trust per bucket, from `t_from` s after start."""
    recs, _ = load(name)
    if not recs:
        return []
    t0 = min(r["t_send"] for r in recs)
    out, b = [], t_from
    while b <= until:
        sel = [r["trust"] for r in recs
               if r.get("atk") and b <= r["t_send"] - t0 < b + step
               and isinstance(r.get("trust"), (int, float)) and r["trust"] >= 0]
        out.append((b, statistics.median(sel) if sel else float("nan")))
        b += step
    return out


def collapse_delay(name, step=1.0, t_from=25.0, until=90.0, thr=0.05):
    """Seconds from attack start until the attacker's median trust is < thr.

    This is the quantity the trust-update ordering actually moves: it decides
    how many *observed* queries it takes for the identity to be driven to zero
    trust, hence how long the per-identity allowance stays open.
    """
    tl = timeline(name, step=step, t_from=t_from, until=until)
    for t, v in tl:
        if v == v and v < thr:          # v == v filters NaN
            return t - 25.0
    return float("inf")


KEYS = [("n_atk", "attack queries in window", "%d"),
        ("atk_offered_qps", "attack offered (q/s)", "%.0f"),
        ("atk_ok_qps", "attack *admitted* (q/s)", "%.0f"),
        ("DR", "attack mitigation DR", "%.3f"),
        ("trust_atk_med", "median trust of attacker", "%.3f"),
        ("trust_atk_zero_frac", "share of attacker queries at trust~0", "%.3f"),
        ("allowance_qps_per_id", "implied allowance (q/s per id)", "%.1f"),
        ("trust_leg_med", "median trust of legit users", "%.3f"),
        ("leg_SQR", "legit SQR", "%.3f"),
        ("leg_ok", "legit served", "%d"),
        ("leg_P99", "legit P99 (ms)", "%.1f")]


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 1
    a, b = sys.argv[1], sys.argv[2]
    sa, sb = summarise(a), summarise(b)
    if not sa or not sb:
        print("missing raw data for one of the runs")
        return 1
    print("shipped  (A) = %s" % a)
    print("pre-fix  (B) = %s\n" % b)
    print("%-38s %14s %14s %11s" % ("metric", "A shipped", "B pre-fix", "B vs A"))
    for k, label, fmt in KEYS:
        va, vb = sa[k], sb[k]
        ratio = ("%10.2fx" % (vb / va)) if va else "%11s" % "-"
        print("%-38s %14s %14s %s" % (label, fmt % va, fmt % vb, ratio))
    recs, _ = load(a)
    print("\ntrust-collapse latency (s from attack start, median attacker "
          "trust < 0.05)")
    print("  A shipped : %5.1f s" % collapse_delay(a))
    print("  B pre-fix : %5.1f s" % collapse_delay(b))
    print("\nmedian attacker trust, 2.5 s buckets")
    print("%-8s %14s %14s" % ("t (s)", "A shipped", "B pre-fix"))
    for (t, ta), (_, tb) in zip(timeline(a), timeline(b)):
        print("%-8.1f %14.3f %14.3f" % (t, ta, tb))
    return 0


if __name__ == "__main__":
    sys.exit(main())
