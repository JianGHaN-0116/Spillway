#!/usr/bin/env python3
"""Scenario definitions + single-run driver."""
import argparse
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.environ.get("DASFAA_ROOT",
                                     os.path.join(HERE, "..")))
PY = os.environ.get("DASFAA_PYTHON", sys.executable)
RAW = os.path.join(ROOT, "results", "raw")

LEGIT_OLTP = dict(mode="oltp", qps=220, users=400)
LEGIT_OLAP = dict(mode="olap", qps=2, users=24)
BURST = dict(mode="burst", qps=220, users=400,
             burst_start=25.0, burst_end=55.0, burst_mult=6.0)

# Attacks begin only after a legitimate warm-up phase so that (i) the
# behavioural windows are populated before the attack and (ii) the measured
# window captures the steady state of the defence, not its cold start.
ATTACK_START = 25.0

SCENARIOS = {
    "E1_oltp": [dict(LEGIT_OLTP)],
    "E2_olap": [dict(LEGIT_OLAP)],
    "E3_burst": [dict(BURST)],
    "E4_lowcost": [dict(LEGIT_OLTP), dict(LEGIT_OLAP),
                   dict(mode="attack", qps=2500, users=20, attack="low_cost")],
    "E5_highcost": [dict(LEGIT_OLTP), dict(LEGIT_OLAP),
                    dict(mode="attack", qps=15, users=10, attack="high_cost")],
    "E6_slow": [dict(LEGIT_OLTP), dict(LEGIT_OLAP),
                dict(mode="attack", qps=10, users=8, attack="slow_flood")],
    "E7_repeat": [dict(LEGIT_OLTP), dict(LEGIT_OLAP),
                  dict(mode="attack", qps=1500, users=10,
                       attack="semantic_repeat")],
    "E8_mixed": [dict(LEGIT_OLTP), dict(LEGIT_OLAP),
                 dict(mode="attack", qps=1000, users=10, attack="low_cost"),
                 dict(mode="attack", qps=6, users=6, attack="high_cost"),
                 dict(mode="attack", qps=500, users=6, attack="semantic_repeat"),
                 dict(mode="attack", qps=4, users=4, attack="slow_flood")],
    "E9_burst_atk": [dict(BURST),
                     dict(mode="attack", qps=1000, users=10, attack="low_cost"),
                     dict(mode="attack", qps=6, users=6, attack="high_cost")],
    # E10 : adaptive adversary.  Rotating identities whose per-identity
    # window never shows a sustained rate, issuing the ordinary template mix
    # (80% transactional / 20% analytical) so neither the semantic nor the
    # cost features carry a signature.  120 identities in cohorts of 30 that
    # change every 10 s => each identity runs at 8 q/s for 10 s and rests;
    # 240 q/s in total, of which ~48 q/s is analytical.
    "E10_adaptive": [dict(LEGIT_OLTP), dict(LEGIT_OLAP),
                     dict(mode="attack", qps=240, users=120, attack="adaptive",
                          rotate_every=10.0, cohort=30)],
    # E11 : template churn.  200 q/s from 20 identities (10 q/s each, a rate no
    # rate limit would question) in which every request is structurally new, so
    # the per-template cost cache never hits.  The queries are cheap; the target
    # is the proxy's own control plane.
    "E11_churn": [dict(LEGIT_OLTP), dict(LEGIT_OLAP),
                  dict(mode="attack", qps=1000, users=40,
                       attack="template_churn")],
    # ---- W4 (reviewer Q3): Sybil and trust-farming -------------------------
    # E12_sybilN : N fresh identities each injecting cheap queries at exactly
    # the per-identity allowance floor (8 q/s), so the identity gate cannot
    # bite below it.  The aggregate N x 8 q/s can only be bounded by the
    # scheduler's band isolation and the controller, not by the allowance --
    # this is the "what does a Sybil pool buy?" experiment.
    "E12_sybil25": [dict(LEGIT_OLTP), dict(LEGIT_OLAP),
                    dict(mode="attack", qps=200, users=25, attack="low_cost")],
    "E12_sybil50": [dict(LEGIT_OLTP), dict(LEGIT_OLAP),
                    dict(mode="attack", qps=400, users=50, attack="low_cost")],
    "E12_sybil100": [dict(LEGIT_OLTP), dict(LEGIT_OLAP),
                     dict(mode="attack", qps=800, users=100, attack="low_cost")],
    # E13_farm : trust farming.  The same ten identities first behave like
    # ordinary users (normal mix, 3 q/s each) for the whole warm-up, building
    # trust to ~1.0, then switch to a semantic-repeat flood at 50 q/s each.
    # E13_nofarm is the identical flood with no farming phase, so the
    # difference isolates what farmed trust buys.  Both flood clients use the
    # same uid range (atk001..atk010); qid spaces collide across clients but
    # the proxy keys pending replies per connection, so that is harmless.
    "E13_farm": [dict(LEGIT_OLTP), dict(LEGIT_OLAP),
                 dict(mode="attack", qps=30, users=10, attack="adaptive",
                      start_delay=0.0, duration=25.0),
                 dict(mode="attack", qps=500, users=10,
                      attack="semantic_repeat")],
    "E13_nofarm": [dict(LEGIT_OLTP), dict(LEGIT_OLAP),
                   dict(mode="attack", qps=500, users=10,
                        attack="semantic_repeat")],
    # E13_farm2 : same farming question, but the cover traffic is genuinely
    # legitimate-shaped (pure OLTP at 1 q/s per identity -- the first farm
    # design used the 80/20 adaptive mix at 3 q/s, which the behaviour view
    # correctly reads as abusive, so it never built trust).
    "E13_farm2": [dict(LEGIT_OLTP), dict(LEGIT_OLAP),
                  dict(mode="attack", qps=10, users=10, attack="cover",
                       start_delay=0.0, duration=25.0),
                  dict(mode="attack", qps=500, users=10,
                       attack="semantic_repeat")],
    # Low-and-slow adaptive workload; population and per-identity rate are
    # overridden by the revision matrix so aggregate pressure is explicit.
    "E14_low_slow": [dict(LEGIT_OLTP), dict(LEGIT_OLAP),
                     dict(mode="attack", qps=400, users=200,
                          attack="adaptive", rotate_every=0, cohort=0)],
}


def wait_for_port(port, timeout=60.0, host="127.0.0.1"):
    """Block until the proxy is actually accepting connections."""
    import socket
    t0 = time.time()
    while time.time() - t0 < timeout:
        s = socket.socket()
        s.settimeout(1.0)
        try:
            s.connect((host, port))
            s.close()
            return True
        except Exception:
            try:
                s.close()
            except Exception:
                pass
            time.sleep(0.5)
    raise RuntimeError("proxy on port %d did not become ready" % port)


def run_one(scenario, method, duration=90, warmup=15, port=9100, tag="",
            attack_qps=None, extra_args=(), concurrency=None, seed=1,
            component_overrides=None):
    # Copy components before applying per-run overrides.  The adaptive
    # robustness matrix varies the identity population; mutating SCENARIOS
    # here would make later runs depend on the order of the matrix.
    comps = [dict(c) for c in SCENARIOS[scenario]]
    for idx, override in (component_overrides or {}).items():
        if idx < 0 or idx >= len(comps):
            raise ValueError("component override index out of range: %s" % idx)
        comps[idx].update(override)
    os.makedirs(RAW, exist_ok=True)
    subprocess.run("pkill -f 'dbdefense.proxy' || true", shell=True)
    time.sleep(1.5)

    name = "%s__%s%s" % (scenario, method, ("_" + tag) if tag else "")
    proxy_out = os.path.join(RAW, "proxy_%s.log" % name)
    cmd = [PY, "-m", "dbdefense.proxy", "--method", method,
           "--port", str(port), "--duration", str(duration + 30),
           "--log-dir", RAW]
    if concurrency:
        cmd += ["--concurrency", str(concurrency)]
    cmd += list(extra_args)
    penv = dict(os.environ)
    penv["DASFAA_RUN_NAME"] = name
    proxy = subprocess.Popen(cmd, cwd=ROOT, env=penv,
                             stdout=open(proxy_out, "w"),
                             stderr=subprocess.STDOUT)
    time.sleep(1)
    wait_for_port(port, timeout=90)
    clients = []
    has_attack = any(c["mode"] == "attack" for c in comps)
    for i, c in enumerate(comps):
        qps = c["qps"]
        if c["mode"] == "attack" and attack_qps:
            qps = attack_qps if isinstance(attack_qps, (int, float)) \
                else attack_qps.get(c["attack"], qps)
        out = os.path.join(RAW, "%s.c%d.jsonl" % (name, i))
        cc = [PY, "traffic/client.py", "--host", "127.0.0.1",
              "--port", str(port), "--mode", c["mode"], "--qps", str(qps),
              "--duration", str(c.get("duration", duration)), "--users",
              str(c["users"]),
              "--attack", c.get("attack", "none"), "--conn",
              str(48 if c["mode"] == "attack" else 24),
              "--seed", str(seed * 100 + i),
              "--burst-start", str(c.get("burst_start", 0)),
              "--burst-end", str(c.get("burst_end", 0)),
              "--burst-mult", str(c.get("burst_mult", 10)),
              "--rotate-every", str(c.get("rotate_every", 0)),
              "--cohort", str(c.get("cohort", 0)),
              "--start-delay", str(c.get("start_delay",
                                         ATTACK_START if c["mode"] == "attack"
                                         else 0)),
              "--out", out, "--tag", name]
        clients.append(subprocess.Popen(cc, cwd=ROOT,
                                        stdout=open(os.path.join(
                                            RAW, "client_%s.c%d.log" % (name, i)), "w"),
                                        stderr=subprocess.STDOUT))
    t0 = time.time()
    for c in clients:
        c.wait()
    print("[run] %s clients done in %.1fs" % (name, time.time() - t0), flush=True)
    # measurement window: steady state of the attack phase
    with open(os.path.join(RAW, "%s.meta.json" % name), "w") as f:
        json.dump({"warmup": (ATTACK_START + 5.0) if has_attack else 15.0,
                   "duration": duration, "attack_start": ATTACK_START}, f)
    try:
        proxy.wait(timeout=duration + 60)
    except subprocess.TimeoutExpired:
        proxy.kill()
    time.sleep(3)
    return name


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", required=True)
    ap.add_argument("--method", required=True)
    ap.add_argument("--duration", type=float, default=90)
    ap.add_argument("--port", type=int, default=9100)
    ap.add_argument("--tag", default="")
    ap.add_argument("--attack-qps", type=float, default=0)
    ap.add_argument("--concurrency", type=int, default=0)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--set", default="")     # extra proxy args, comma sep
    a = ap.parse_args()
    extra = a.set.split(",") if a.set else []
    n = run_one(a.scenario, a.method, a.duration, port=a.port, tag=a.tag,
                attack_qps=(a.attack_qps or None), extra_args=extra,
                concurrency=(a.concurrency or None), seed=a.seed)
    print("[run] NAME=%s" % n)


if __name__ == "__main__":
    main()
