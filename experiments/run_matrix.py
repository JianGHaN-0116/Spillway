#!/usr/bin/env python3
"""Drive the full experimental programme."""
import argparse
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, "/root/dasfaa")
from experiments.run_experiment import run_one, SCENARIOS   # noqa: E402

ROOT = "/root/dasfaa"

MAIN = {
    "E1_oltp": ["none", "proposed"],
    "E2_olap": ["none", "proposed"],
    "E3_burst": ["none", "qps", "anomaly", "proposed"],
    "E4_lowcost": ["none", "qps", "anomaly", "autoencoder", "cost", "proposed"],
    "E5_highcost": ["none", "qps", "anomaly", "autoencoder", "cost", "proposed"],
    "E6_slow": ["none", "qps", "anomaly", "autoencoder", "cost", "proposed"],
    "E7_repeat": ["none", "qps", "anomaly", "autoencoder", "cost", "proposed"],
    "E8_mixed": ["none", "qps", "anomaly", "autoencoder", "cost", "proposed"],
    "E9_burst_atk": ["none", "qps", "anomaly", "autoencoder", "cost", "proposed"],
    "E10_adaptive": ["none", "qps", "anomaly", "autoencoder", "cost", "proposed", "proposed_group", "proposed_pressure", "proposed_full"],
    "E11_churn": ["none", "qps", "anomaly", "autoencoder", "cost", "proposed", "proposed_novelty", "proposed_full"],
}

ABLATION = ["proposed", "wo_semantic", "wo_cost", "wo_behavior",
            "wo_system", "wo_feedback", "proposed_group",
            "proposed_pressure", "proposed_novelty", "proposed_full"]


def phase_adaptive_full(duration, seed):
    """Full group/pressure/novelty robustness matrix."""
    for n in (25, 50, 100, 200):
        for m in ("proposed", "proposed_group", "proposed_pressure", "proposed_full"):
            # Keep the attack intensity proportional to the actual identity
            # population.  Earlier runs only changed the output suffix while
            # still launching E10's fixed 120 identities.
            run_one("E10_adaptive", m, duration=duration, seed=seed,
                    tag="v2_u%d" % n, extra_args=[],
                    component_overrides={2: {
                        "users": n,
                        "qps": 2 * n,
                        "cohort": max(1, n // 4),
                    }})
    for n in (25, 50, 100):
        for m in ("proposed", "proposed_group", "proposed_full"):
            run_one("E12_sybil%d" % n, m, duration=duration, seed=seed,
                    tag="v2")
    for m in ("proposed", "proposed_novelty", "proposed_full"):
        run_one("E11_churn", m, duration=duration, seed=seed,
                tag="v2")


def phase_main(duration, seed):
    for sc, methods in MAIN.items():
        for m in methods:
            t = time.time()
            n = run_one(sc, m, duration=duration, seed=seed)
            print("[matrix] %s done in %.0fs" % (n, time.time() - t), flush=True)
            time.sleep(4)


def phase_ablation(duration, seed):
    for sc in ("E5_highcost", "E8_mixed"):
        for m in ABLATION:
            t = time.time()
            n = run_one(sc, m, duration=duration, seed=seed)
            print("[ablation] %s done in %.0fs" % (n, time.time() - t), flush=True)
            time.sleep(4)


def phase_stress(duration, seed):
    for rate in (500, 1000, 2000, 3000, 4000):
        for m in ("none", "qps", "anomaly", "proposed"):
            t = time.time()
            n = run_one("E4_lowcost", m, duration=duration, seed=seed,
                        tag="r%d" % rate, attack_qps=rate)
            print("[stress] %s done in %.0fs" % (n, time.time() - t), flush=True)
            time.sleep(4)


def phase_sensitivity(duration, seed):
    sc = "E8_mixed"
    for w in (30, 60, 120):
        n = run_one(sc, "proposed", duration=duration, seed=seed,
                    tag="w%d" % w, extra_args=["--window", str(w)])
        print("[sens] %s" % n, flush=True)
        time.sleep(4)
    for th in (0.55, 0.65, 0.75, 0.85):
        n = run_one(sc, "proposed", duration=duration, seed=seed,
                    tag="t%02d" % int(th * 100),
                    extra_args=["--theta-high", str(th)])
        print("[sens] %s" % n, flush=True)
        time.sleep(4)
    for q in (0.30, 0.40, 0.50, 0.60):
        n = run_one(sc, "proposed", duration=duration, seed=seed,
                    tag="q%02d" % int(q * 100),
                    extra_args=["--quota-h", str(q)])
        print("[sens] %s" % n, flush=True)
        time.sleep(4)


def phase_repeats(duration, seed):
    """Re-run the headline scenarios under extra seeds for variance reporting."""
    for sd in (2, 3):
        for sc in ("E8_mixed", "E4_lowcost"):
            for m in ("none", "qps", "anomaly", "autoencoder", "cost",
                      "proposed"):
                t = time.time()
                n = run_one(sc, m, duration=duration, seed=sd,
                            tag="s%02d" % sd)
                print("[repeat] %s done in %.0fs" % (n, time.time() - t),
                      flush=True)
                time.sleep(4)


def phase_frontier(duration, seed):
    """Sweep the two detection baselines over their own operating point.

    A single arbitrary threshold invites the objection that the baseline was
    tuned for our benefit.  These runs trace each baseline's
    mitigation/false-positive frontier so the comparison can be made against
    the whole frontier rather than against one setting.
    """
    jobs = []
    for sc in ("E10_adaptive", "E4_lowcost"):
        # QPS limit: the per-identity allowance of the *rate* baseline
        for v in (10, 30, 60, 120, 240):
            jobs.append((sc, "qps", "q%d" % v, ["--qps-limit", str(v)]))
    for v in (15, 30, 45, 60, 75):
        # Isolation-forest score threshold
        jobs.append(("E10_adaptive", "anomaly", "a%02d" % v,
                     ["--anom-threshold", str(v / 100.0)]))
    for sc, m, tag, extra in jobs:
        t = time.time()
        n = run_one(sc, m, duration=duration, seed=seed, tag=tag,
                    extra_args=extra)
        print("[frontier] %s done in %.0fs" % (n, time.time() - t), flush=True)
        time.sleep(4)


def phase_revision(duration, seed):
    """Full reviewer revision matrix; every listed cell is a full run."""
    for method in ("proposed_full", "wo_allowance", "wo_feedback",
                   "wo_cost_isolation", "wo_trust_discount", "only_allowance"):
        run_one("E10_adaptive", method, duration=duration, seed=seed,
                tag="revision")
        time.sleep(4)

    for users in (200, 500, 1000):
        for per_id in (2, 4, 6):
            tag = "u%d_r%d" % (users, per_id)
            for method in ("none", "qps", "cost_rate", "cost_fair",
                           "cost_anomaly", "proposed_full"):
                run_one("E14_low_slow", method, duration=duration, seed=seed,
                        tag=tag, component_overrides={2: {
                            "users": users, "qps": users * per_id,
                            "rotate_every": 0, "cohort": 0}})
                time.sleep(4)

    for scenario in ("E4_lowcost", "E5_highcost", "E6_slow",
                     "E8_mixed", "E10_adaptive"):
        for method in ("cost_rate", "cost_fair", "cost_anomaly",
                       "proposed_full"):
            run_one(scenario, method, duration=duration, seed=seed,
                    tag="revision")
            time.sleep(4)


def phase_overhead(duration, seed):
    """direct / passthrough / feature-only / full, on a pure OLTP load."""
    import socket

    def write_meta(name, dur):
        # run_experiment emits a .meta.json for every regular run; the overhead
        # driver launches the client itself, so do the same explicitly here --
        # aggregate.py needs the declared duration to size the measurement
        # window (a missing meta file would under-report goodput).
        with open("/root/dasfaa/results/raw/%s.meta.json" % name, "w") as f:
            json.dump({"warmup": 15.0, "duration": float(dur)}, f)

    env = dict(os.environ)
    # (a) database only
    subprocess.run("pkill -f 'dbdefense.direct' || true", shell=True)
    time.sleep(1)
    name = "OH_direct"
    p = subprocess.Popen(["/root/dasfaa/venv/bin/python", "-m", "dbdefense.direct",
                          "--port", "9200", "--duration", str(duration + 20)],
                         cwd=ROOT, stdout=open("/root/dasfaa/results/raw/oh_direct.log", "w"),
                         stderr=subprocess.STDOUT)

    def wait(port, to=60):
        t0 = time.time()
        while time.time() - t0 < to:
            s = socket.socket()
            s.settimeout(1)
            try:
                s.connect(("127.0.0.1", port))
                s.close()
                return
            except Exception:
                s.close()
                time.sleep(0.5)

    wait(9200)
    c = subprocess.Popen(["/root/dasfaa/venv/bin/python", "traffic/client.py",
                          "--port", "9200", "--mode", "oltp", "--qps", "150",
                          "--duration", str(duration), "--users", "150",
                          "--conn", "32",
                          "--out", "/root/dasfaa/results/raw/OH1__direct.c0.jsonl"],
                         cwd=ROOT)
    c.wait()
    p.wait()
    write_meta("OH1__direct", duration)
    print("[overhead] %s" % name, flush=True)

    # (b)-(d) through the proxy with increasing amounts of machinery
    for meth, tag in (("passthrough", "OH_passthrough"),
                      ("none", "OH_feature"),
                      ("proposed", "OH_full")):
        subprocess.run("pkill -f 'dbdefense.proxy' || true", shell=True)
        time.sleep(2)
        penv = dict(os.environ)
        penv["DASFAA_RUN_NAME"] = "OH1__%s" % meth
        pr = subprocess.Popen(["/root/dasfaa/venv/bin/python", "-m", "dbdefense.proxy",
                               "--method", meth, "--port", "9100",
                               "--duration", str(duration + 25),
                               "--log-dir", "/root/dasfaa/results/raw"],
                              cwd=ROOT, env=penv,
                              stdout=open("/root/dasfaa/results/raw/oh_%s.log" % meth, "w"),
                              stderr=subprocess.STDOUT)
        wait(9100)
        cl = subprocess.Popen(["/root/dasfaa/venv/bin/python", "traffic/client.py",
                               "--port", "9100", "--mode", "oltp", "--qps", "150",
                               "--duration", str(duration), "--users", "150",
                               "--conn", "32",
                               "--out", "/root/dasfaa/results/raw/OH1__%s.c0.jsonl" % meth],
                              cwd=ROOT)
        cl.wait()
        pr.wait()
        write_meta("OH1__%s" % meth, duration)
        print("[overhead] %s" % tag, flush=True)
        time.sleep(3)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", default="main",
                    choices=["main", "ablation", "stress", "sensitivity",
                             "overhead", "repeats", "frontier", "adaptive_full",
                             "revision", "all"])
    ap.add_argument("--duration", type=float, default=90)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    if a.phase == "all":
        for p in ("main", "ablation", "stress", "sensitivity", "adaptive_full", "overhead"):
            globals()["phase_" + p](a.duration, a.seed)
    else:
        globals()["phase_" + a.phase](a.duration, a.seed)


if __name__ == "__main__":
    main()
