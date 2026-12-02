#!/usr/bin/env python3
"""Run the W2 (parameter sensitivity) and W4 (Sybil / trust-farming) matrices.

Driven entirely through run_experiment.py with environment overrides, so the
shipped defaults and every number in the paper are untouched.  All sweep runs
use a 60 s client duration (measurement window [30 s, 60 s]); comparisons are
within the sweep, not against the paper's [30 s, 90 s] numbers.

W2a risk-fusion weights (w_A, w_B, w_S), on E4 (cheap flood) and E7 (M-band):
    base (0.45/0.40/0.15), A-heavy, B-heavy, S-heavy, S=0.
W2b per-identity allowance (A_min, A_max), same scenarios:
    base (8/20), A_min 4, A_min 16, A_max 40.
W2c trust discount kappa on E5 (the expensive-flood scenario where the
    costly legitimate class lives): 0.0 / 0.5 (base) / 1.0.
W4a Sybil floor flood: E12_sybil{25,50,100} under proposed, sybil100 under
    none as the undefended reference.
W4b trust farming: E13_farm vs E13_nofarm under proposed.

Run:  venv/bin/python experiments/run_sweep_w24.py [w2a|w2b|w2c|w4a|w4b|all]
"""
import os
import subprocess
import sys

PY = "/root/dasfaa/venv/bin/python"
ROOT = "/root/dasfaa"
DUR = 60


def run(scenario, method="proposed", tag="", env=None, duration=DUR):
    e = dict(os.environ)
    e.update(env or {})
    cmd = [PY, "experiments/run_experiment.py", "--scenario", scenario,
           "--method", method, "--duration", str(duration), "--tag", tag]
    print("[sweep] %-14s %-9s %-8s %s"
          % (scenario, method, tag or "-",
             " ".join("%s=%s" % kv for kv in sorted((env or {}).items()))),
          flush=True)
    r = subprocess.run(cmd, cwd=ROOT, env=e,
                       stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    print("[sweep]   -> rc=%d" % r.returncode, flush=True)


WEIGHT_SETS = [
    ("w_base", {}),
    ("w_A60",  {"DASFAA_W_ANOM": "0.60", "DASFAA_W_BEH": "0.25"}),
    ("w_B55",  {"DASFAA_W_ANOM": "0.30", "DASFAA_W_BEH": "0.55"}),
    ("w_S30",  {"DASFAA_W_SYS": "0.30", "DASFAA_W_BEH": "0.25"}),
    ("w_S00",  {"DASFAA_W_SYS": "0.00", "DASFAA_W_ANOM": "0.53",
                "DASFAA_W_BEH": "0.47"}),
]
ALLOW_SETS = [
    ("a_base", {}),
    ("a_min4",  {"DASFAA_IDQPS_MIN": "4"}),
    ("a_min16", {"DASFAA_IDQPS_MIN": "16"}),
    ("a_max40", {"DASFAA_IDQPS_MAX": "40"}),
]


def w2a():
    for tag, env in WEIGHT_SETS:
        for scen in ("E4_lowcost", "E7_repeat"):
            run(scen, tag=tag, env=env)


def w2b():
    for tag, env in ALLOW_SETS:
        for scen in ("E4_lowcost", "E7_repeat"):
            run(scen, tag=tag, env=env)


def w2c():
    for tag, env in (("k_base", {}),
                     ("k_00", {"DASFAA_TRUST_DISCOUNT": "0.0"}),
                     ("k_10", {"DASFAA_TRUST_DISCOUNT": "1.0"})):
        run("E5_highcost", tag=tag, env=env)


def w4a():
    for n in (25, 50, 100):
        run("E12_sybil%d" % n)
    run("E12_sybil100", method="none", tag="ref")


def w4b():
    run("E13_farm")
    run("E13_nofarm")


def w4b2():
    # corrected farming design: cover traffic is pure OLTP at a legitimate
    # per-identity rate, so any trust gain is genuinely *farmed*.
    run("E13_farm2")


def w2c90():
    # W2c re-run at the paper's [30,90] window: with a 30 s window the E5
    # costly class has not yet degraded (queue build-up is slow there), so the
    # kappa comparison must use the same window as Table 1.
    for tag, env in (("k_base90", {}),
                     ("k_0090", {"DASFAA_TRUST_DISCOUNT": "0.0"}),
                     ("k_1090", {"DASFAA_TRUST_DISCOUNT": "1.0"})):
        run("E5_highcost", tag=tag, env=env, duration=90)


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    fns = {"w2a": w2a, "w2b": w2b, "w2c": w2c, "w4a": w4a, "w4b": w4b,
           "w4b2": w4b2, "w2c90": w2c90}
    if which == "all":
        for f in fns.values():
            f()
    else:
        fns[which]()


if __name__ == "__main__":
    main()
