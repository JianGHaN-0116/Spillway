#!/usr/bin/env python3
"""Aggregate the W2/W4 sweep runs into reviewer-facing tables.

Reuses analysis/aggregate.py for the standard window metrics and
analysis/diag_trust_reject.py for the trust-collapse machinery, so the
definitions here are exactly the paper's definitions (only the window is
shorter: [30 s, 60 s] instead of [30 s, 90 s]).

Run:  venv/bin/python analysis/agg_sweep_w24.py [w2a|w2b|w2c|w4a|w4b|all]
"""
import os
import statistics
import sys

sys.path.insert(0, "/root/dasfaa/analysis")
import aggregate            # noqa: E402
import diag_trust_reject as dtr  # noqa: E402

W2_SCEN = ("E4_lowcost", "E7_repeat")


def std(name):
    m = aggregate.analyze(name)
    if m is None:
        print("  !! missing %s" % name)
        return None
    return m


def table_w2(title, rows):
    print("\n=== %s ===" % title)
    hdr = ("%-26s %7s %7s %9s %9s %10s %9s %9s"
           % ("run", "DR", "SQR", "cheapSQR", "costlySQR", "cheapP99ms",
              "P99ms", "atkQPSin"))
    print(hdr)
    for name in rows:
        m = std(name)
        if m:
            print("%-26s %7.3f %7.3f %9.3f %9.3f %10.1f %9.1f %9.1f"
                  % (name.replace("__proposed", ""), m["DR"], m["SQR"],
                     m["cheap_SQR"], m["costly_SQR"], m["cheap_P99"],
                     m["P99"], m["atk_goodput"]))


def w2a():
    rows = ["%s__proposed%s" % (s, t)
            for t in ("", "_w_A60", "_w_B55", "_w_S30", "_w_S00")
            for s in W2_SCEN]
    table_w2("W2a risk-fusion weights (w_A/w_B/w_S), window [30,60]", rows)


def w2b():
    rows = ["%s__proposed%s" % (s, t)
            for t in ("_a_base", "_a_min4", "_a_min16", "_a_max40")
            for s in W2_SCEN]
    table_w2("W2b allowance (A_min, A_max), window [30,60]", rows)


def w2c():
    rows = ["E5_highcost__proposed%s" % t for t in ("_k_base", "_k_00", "_k_10")]
    table_w2("W2c trust discount kappa on E5, window [30,60]", rows)


def w2c90():
    rows = ["E5_highcost__proposed%s" % t
            for t in ("_k_base90", "_k_0090", "_k_1090")]
    table_w2("W2c trust discount kappa on E5, paper window [30,90]", rows)


def w4a():
    print("\n=== W4a Sybil floor flood (N ids x 8 q/s cheap), window [30,60] ===")
    print("%-24s %7s %7s %9s %9s %10s %8s %9s %8s"
          % ("run", "DR", "SQR", "cheapSQR", "costlySQR", "cheapP99ms",
             "atkIn", "atkTrMed", "dbTPS"))
    for name in ("E12_sybil25__proposed", "E12_sybil50__proposed",
                 "E12_sybil100__proposed", "E12_sybil100__none_ref"):
        m = std(name)
        if not m:
            continue
        s = dtr.summarise(name)
        print("%-24s %7.3f %7.3f %9.3f %9.3f %10.1f %8.1f %9.3f %8.1f"
              % (name.replace("__proposed", ""), m["DR"], m["SQR"],
                 m["cheap_SQR"], m["costly_SQR"], m["cheap_P99"],
                 m["atk_goodput"],
                 s["trust_atk_med"] if s else -1, m["db_tps"]))


def first_seconds(name, secs=(1.0, 2.0, 5.0, 10.0)):
    """Attacker queries admitted in the first `secs` of the flood (from t=25)."""
    recs, _ = dtr.load(name)
    if not recs:
        return {}
    t0 = min(r["t_send"] for r in recs)
    atk = [r for r in recs if r.get("atk") and r["t_send"] - t0 >= 25.0]
    out = {}
    for k in secs:
        sel = [r for r in atk if r["t_send"] - t0 < 25.0 + k]
        ok = [r for r in sel if r.get("status") == "ok"]
        out[k] = (len(ok), len(sel))
    # median attacker trust in the first second of the flood
    t1 = [r["trust"] for r in atk
          if isinstance(r.get("trust"), (int, float)) and r["trust"] >= 0
          and r["t_send"] - t0 < 26.0]
    out["trust_first"] = statistics.median(t1) if t1 else float("nan")
    return out


def farm_phase_trust(name, lo=20.0, hi=25.0):
    """Median trust of the attack identities during the cover/farm phase, i.e.
    did the farm actually build trust before the flood starts at t=25."""
    recs, _ = dtr.load(name)
    if not recs:
        return float("nan")
    t0 = min(r["t_send"] for r in recs)
    sel = [r["trust"] for r in recs if r.get("atk")
           and lo <= r["t_send"] - t0 < hi
           and isinstance(r.get("trust"), (int, float)) and r["trust"] >= 0]
    return statistics.median(sel) if sel else float("nan")


def w4b():
    print("\n=== W4b trust farming: E13_farm(2) vs E13_nofarm ===")
    for name in ("E13_farm__proposed", "E13_farm2__proposed",
                 "E13_nofarm__proposed"):
        m = std(name)
        s = dtr.summarise(name)
        fs = first_seconds(name)
        print("\n%s" % name)
        print("  median attacker trust during cover phase [20,25]s = %.3f"
              % farm_phase_trust(name))
        if m:
            print("  window [30,60]: DR=%.3f SQR=%.3f cheapSQR=%.3f "
                  "costlySQR=%.3f cheapP99=%.1fms atk_admitted=%.1f q/s"
                  % (m["DR"], m["SQR"], m["cheap_SQR"], m["costly_SQR"],
                     m["cheap_P99"], m["atk_goodput"]))
        if s:
            print("  attacker median trust (window) = %.3f; legit = %.3f"
                  % (s["trust_atk_med"], s["trust_leg_med"]))
        print("  trust-collapse delay from flood start = %s s"
              % ("%.1f" % dtr.collapse_delay(name)))
        print("  median attacker trust in flood's first second = %.3f"
              % fs.get("trust_first", float("nan")))
        for k in (1.0, 2.0, 5.0, 10.0):
            ok, n = fs.get(k, (0, 0))
            print("  flood first %4.1f s: admitted %5d / %5d attacker queries"
                  % (k, ok, n))


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    fns = {"w2a": w2a, "w2b": w2b, "w2c": w2c, "w2c90": w2c90,
           "w4a": w4a, "w4b": w4b}
    if which == "all":
        for f in fns.values():
            f()
    else:
        fns[which]()


if __name__ == "__main__":
    main()
