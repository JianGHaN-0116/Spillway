#!/usr/bin/env python3
"""Scenario definitions + single-run driver."""
import argparse
import json
import os
import subprocess
import sys
import time

PY = "/root/dasfaa/venv/bin/python"
ROOT = "/root/dasfaa"
RAW = os.path.join(ROOT, "results", "raw")

LEGIT_OLTP = dict(mode="oltp", qps=220, users=400)
LEGIT_OLAP = dict(mode="olap", qps=4, users=24)
BURST = dict(mode="burst", qps=220, users=400,
             burst_start=25.0, burst_end=55.0, burst_mult=6.0)

SCENARIOS = {
    "E1_oltp": [dict(LEGIT_OLTP)],
    "E2_olap": [dict(LEGIT_OLAP)],
    "E3_burst": [dict(BURST)],
    "E4_lowcost": [dict(LEGIT_OLTP), dict(LEGIT_OLAP),
                   dict(mode="attack", qps=2500, users=20, attack="low_cost")],
    "E5_highcost": [dict(LEGIT_OLTP), dict(LEGIT_OLAP),
                    dict(mode="attack", qps=60, users=10, attack="high_cost")],
    "E6_slow": [dict(LEGIT_OLTP), dict(LEGIT_OLAP),
                dict(mode="attack", qps=20, users=8, attack="slow_flood")],
    "E7_repeat": [dict(LEGIT_OLTP), dict(LEGIT_OLAP),
                  dict(mode="attack", qps=1500, users=10,
                       attack="semantic_repeat")],
    "E8_mixed": [dict(LEGIT_OLTP), dict(LEGIT_OLAP),
                 dict(mode="attack", qps=1200, users=10, attack="low_cost"),
                 dict(mode="attack", qps=30, users=6, attack="high_cost"),
                 dict(mode="attack", qps=700, users=6, attack="semantic_repeat"),
                 dict(mode="attack", qps=10, users=4, attack="slow_flood")],
    "E9_burst_atk": [dict(BURST),
                     dict(mode="attack", qps=1200, users=10, attack="low_cost"),
                     dict(mode="attack", qps=25, users=6, attack="high_cost")],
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
            attack_qps=None, extra_args=(), concurrency=None, seed=1):
    comps = SCENARIOS[scenario]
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
    for i, c in enumerate(comps):
        qps = c["qps"]
        if c["mode"] == "attack" and attack_qps:
            qps = attack_qps if isinstance(attack_qps, (int, float)) \
                else attack_qps.get(c["attack"], qps)
        out = os.path.join(RAW, "%s.c%d.jsonl" % (name, i))
        cc = [PY, "traffic/client.py", "--host", "127.0.0.1",
              "--port", str(port), "--mode", c["mode"], "--qps", str(qps),
              "--duration", str(duration), "--users", str(c["users"]),
              "--attack", c.get("attack", "none"), "--conn",
              str(48 if c["mode"] == "attack" else 24),
              "--seed", str(seed * 100 + i),
              "--burst-start", str(c.get("burst_start", 0)),
              "--burst-end", str(c.get("burst_end", 0)),
              "--burst-mult", str(c.get("burst_mult", 10)),
              "--out", out, "--tag", name]
        clients.append(subprocess.Popen(cc, cwd=ROOT,
                                        stdout=open(os.path.join(
                                            RAW, "client_%s.c%d.log" % (name, i)), "w"),
                                        stderr=subprocess.STDOUT))
    t0 = time.time()
    for c in clients:
        c.wait()
    print("[run] %s clients done in %.1fs" % (name, time.time() - t0), flush=True)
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
