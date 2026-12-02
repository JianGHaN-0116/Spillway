#!/usr/bin/env python3
"""Re-run only the configurations whose code path changed.

The per-identity allowance and the arrival-time trust update live in the
*proposed* mode, so the five baselines are unaffected and must NOT be
re-run (that would cost three extra hours and is unnecessary).  The
ablation variants (wo_*) are proposed mode too, so they are included.

Run names are the canonical ones, so the existing result files are
overwritten in place and summary.csv / make_tables.py keep working.
"""
import sys
import time

sys.path.insert(0, "/root/dasfaa")
from experiments.run_experiment import run_one          # noqa: E402
from experiments.run_matrix import phase_overhead       # noqa: E402

DUR = 90.0
SENS_DUR = 80.0

MAIN_SCENARIOS = ["E1_oltp", "E2_olap", "E3_burst", "E4_lowcost",
                  "E5_highcost", "E6_slow", "E7_repeat", "E8_mixed",
                  "E9_burst_atk"]
ABLATION = ["proposed", "wo_semantic", "wo_cost", "wo_behavior",
            "wo_system", "wo_feedback"]


def go(label, *args, **kw):
    t = time.time()
    n = run_one(*args, **kw)
    print("[%s] %s done in %.0fs" % (label, n, time.time() - t),
          flush=True)
    time.sleep(4)
    return n


def main():
    print("=== rerun proposed-only start ===", flush=True)

    for sc in MAIN_SCENARIOS:
        go("main", sc, "proposed", duration=DUR)

    for sc in ("E5_highcost", "E8_mixed"):
        for m in ABLATION:
            if sc == "E8_mixed" and m == "proposed":
                continue          # already produced by the main phase
            go("ablation", sc, m, duration=DUR)

    for rate in (500, 1000, 2000, 3000, 4000):
        go("stress", "E4_lowcost", "proposed", duration=SENS_DUR,
           tag="r%d" % rate, attack_qps=rate)

    for w in (30, 60, 120):
        go("sens-w", "E8_mixed", "proposed", duration=SENS_DUR,
           tag="w%d" % w, extra_args=["--window", str(w)])
    for th in (0.55, 0.65, 0.75, 0.85):
        go("sens-t", "E8_mixed", "proposed", duration=SENS_DUR,
           tag="t%02d" % int(th * 100), extra_args=["--theta-high", str(th)])
    for q in (0.30, 0.40, 0.50, 0.60):
        go("sens-q", "E8_mixed", "proposed", duration=SENS_DUR,
           tag="q%02d" % int(q * 100), extra_args=["--quota-h", str(q)])

    for sd in (2, 3):
        for sc in ("E8_mixed", "E4_lowcost"):
            go("seed", sc, "proposed", duration=DUR, seed=sd,
               tag="s%02d" % sd)

    print("=== overhead phase (all four rows, for a self-consistent table) ===",
          flush=True)
    phase_overhead(60.0, 1)
    print("=== rerun proposed-only DONE ===", flush=True)


if __name__ == "__main__":
    main()
