#!/usr/bin/env python3
"""Learn the legitimate-traffic baseline: fit detectors + normalisers.

Runs a purely legitimate workload through the proxy in passthrough mode,
samples every virtual user's behavioural window once per second, then fits
  * an Isolation Forest,
  * a PCA auto-encoder,
  * the reference statistics used to normalise the risk terms.
"""
import argparse
import json
import os
import subprocess
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.environ.get("DASFAA_ROOT",
                                     os.path.join(HERE, "..", "..")))
sys.path.insert(0, ROOT)
from dbdefense import config
from dbdefense.detection import (AutoEncoderDetector, IsolationForestDetector,
                                 save_models)
from dbdefense.features import BEHAVIOR_DIMS, behavior_vector

PY = os.environ.get("DASFAA_PYTHON", sys.executable)


def run(duration, oltp_qps, olap_qps, port, tag=""):
    env = dict(os.environ)
    # Tag the calibration run so that the behaviour-sample file of a MySQL
    # calibration cannot overwrite the PostgreSQL one (and vice versa).
    env["DASFAA_RUN_NAME"] = "calib" + (("_" + tag) if tag else "")
    subprocess.run("pkill -f 'dbdefense.proxy' || true", shell=True)
    time.sleep(1)
    proxy = subprocess.Popen(
        [PY, "-m", "dbdefense.proxy", "--method", "none", "--port", str(port),
         "--duration", str(duration + 25), "--collect",
         "--log-dir", os.path.join(ROOT, "results", "raw")],
        cwd=ROOT, env=env,
        stdout=open(os.path.join(ROOT, "results", "calib_proxy%s.log")
                    % (("_" + tag) if tag else ""), "w"),
        stderr=subprocess.STDOUT)
    sys.path.insert(0, ROOT)
    from experiments.run_experiment import wait_for_port
    wait_for_port(port, timeout=90)
    clients = []
    specs = [
        ("oltp", oltp_qps, 400, "none"),
        ("olap", olap_qps, 24, "none"),
        ("burst", 150, 300, "none"),
    ]
    for i, (mode, qps, users, atk) in enumerate(specs):
        cmd = [PY, "traffic/client.py", "--host", "127.0.0.1", "--port", str(port),
               "--mode", mode, "--qps", str(qps), "--duration", str(duration),
               "--users", str(users), "--attack", atk, "--conn", "24",
               "--seed", str(10 + i),
               "--burst-start", "20", "--burst-end", "50", "--burst-mult", "6",
               "--out", os.path.join(ROOT, "results", "raw",
                                      "calib_%s.jsonl" % mode)]
        clients.append(subprocess.Popen(cmd, cwd=ROOT, env=env))
    for c in clients:
        c.wait()
    proxy.wait()
    return os.path.join(ROOT, "results", "raw")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--duration", type=float, default=100)
    ap.add_argument("--oltp-qps", type=float, default=220)
    ap.add_argument("--olap-qps", type=float, default=4)
    ap.add_argument("--port", type=int, default=9100)
    # Tag separates per-engine artefacts: a MySQL calibration (tag=mysql)
    # writes calib_mysql.pkl / norm_mysql.json and leaves the PostgreSQL
    # models untouched.
    ap.add_argument("--tag", default="")
    # cost_ref anchors the normalisation of the composite cost score; its
    # scale is engine-specific (planner cost units differ), so each engine
    # re-fits it from its own template probe.
    ap.add_argument("--cost-ref", type=float, default=14.0)
    a = ap.parse_args()

    run(a.duration, a.oltp_qps, a.olap_qps, a.port, tag=a.tag)

    # ---- load the sampled behavioural vectors -------------------------
    path = os.path.join(ROOT, "results", "raw", "behavior_samples%s.json" % (
        ("_calib" + (("_" + a.tag) if a.tag else "")))
    )
    with open(path) as f:
        samples = json.load(f)
    X = np.asarray([s["vec"] for s in samples], dtype=float)
    print("[calib] %d behaviour samples, %d dims" % X.shape)

    X = X[np.isfinite(X).all(axis=1)]
    # ignore the first seconds (cold window)
    X = X[len(X) // 5:]

    raw = []
    for s in samples:
        raw.append(s)

    qps = np.array([s["qps"] for s in raw], dtype=float)
    cr = np.array([s["cost_rate"] for s in raw], dtype=float)
    ent = np.array([s["entropy_norm"] for s in raw], dtype=float)
    mt = np.array([s["max_tpl_ratio"] for s in raw], dtype=float)

    norm = {
        "cost_ref": a.cost_ref,
        "qps_ref": float(np.percentile(qps, 99)) or 1.0,
        "cost_rate_ref": float(np.percentile(cr, 99)) or 1.0,
        "entropy_p50": float(np.percentile(ent[np.isfinite(ent)], 50)) or 0.6,
        "max_tpl_ref": float(np.percentile(mt, 95)) or 0.7,
    }
    print("[calib] reference stats:", json.dumps(norm, indent=2))

    iif = IsolationForestDetector()
    iif.fit(X)
    ae = AutoEncoderDetector()
    ae.fit(X)

    os.makedirs(config.MODEL_DIR, exist_ok=True)
    from dbdefense.features import Normalizer
    nz = Normalizer()
    nz.ref.update(norm)
    sfx = (("_" + a.tag) if a.tag else "")
    save_models(os.path.join(config.MODEL_DIR, "calib%s.pkl" % sfx), iif, nz)
    with open(os.path.join(config.MODEL_DIR, "norm%s.json" % sfx), "w") as f:
        json.dump(norm, f, indent=2)
    save_models(os.path.join(config.MODEL_DIR, "calib_ae%s.pkl" % sfx), ae, nz)

    # sanity: anomaly score distribution on the calibration data itself
    sc = [iif.score(x) for x in X[:2000]]
    print("[calib] IF score on legit: mean=%.3f p95=%.3f p99=%.3f max=%.3f"
          % (np.mean(sc), np.percentile(sc, 95), np.percentile(sc, 99), max(sc)))
    print("[calib] saved models to", config.MODEL_DIR)


if __name__ == "__main__":
    main()
