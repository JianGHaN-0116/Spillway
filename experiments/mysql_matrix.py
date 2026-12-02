#!/usr/bin/env python3
"""Engine-portability study: re-run two headline scenarios on MySQL 8.

The mechanism is *not* re-implemented for MySQL.  The same proxy, cost model,
scheduler, risk engine and workload driver run unchanged behind the ``db``
abstraction layer; only the engine adapters (plan parsing, status counters,
SQL dialect) and the calibration are engine-specific.  This driver therefore
reuses the very same scenario definitions as the PostgreSQL programme, and
tags every run so that the two result sets cannot collide.
"""
import argparse
import os
import sys
import time

sys.path.insert(0, "/root/dasfaa")
from experiments.run_experiment import run_one   # noqa: E402

ROOT = "/root/dasfaa"
TAG = "my"
MODEL = os.path.join(ROOT, "models", "calib_mysql.pkl")
MODEL_AE = os.path.join(ROOT, "models", "calib_ae_mysql.pkl")

# E4 = low-cost flood (the classic QPS attack), E5 = high-cost flood (the
# attack a cost-blind defender cannot distinguish from legitimate analytics).
# Baselines: no defence; static per-identity rate limit; cost-aware admission
# (B3, the closest cost-based prior art); the proposed design.
JOBS = [("E4_lowcost", ["none", "qps", "cost", "proposed"]),
        ("E5_highcost", ["none", "qps", "cost", "proposed"])]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--duration", type=float, default=90)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--only", default="")
    a = ap.parse_args()

    print("[mysql] engine = %s" % os.environ.get("DASFAA_ENGINE", "pg"),
          flush=True)
    for sc, methods in JOBS:
        if a.only and sc != a.only:
            continue
        for m in methods:
            t = time.time()
            model = MODEL_AE if m == "autoencoder" else MODEL
            n = run_one(sc, m, duration=a.duration, seed=a.seed, tag=TAG,
                        extra_args=["--model", model])
            print("[mysql] %s done in %.0fs" % (n, time.time() - t), flush=True)
            time.sleep(4)


if __name__ == "__main__":
    main()
