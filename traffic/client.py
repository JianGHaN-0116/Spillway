#!/usr/bin/env python3
"""Open-loop workload driver.

Spawns a population of virtual users, issues queries through the proxy at a
target rate (Poisson arrivals) and records every response.
"""
import argparse
import asyncio
import json
import os
import random
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.abspath(os.environ.get("DASFAA_ROOT",
                                      os.path.join(_HERE, "..")))
sys.path.insert(0, _ROOT)

from traffic import workload


class Driver:
    def __init__(self, host, port, mode, qps, duration, users, seed=1,
                 n_conn=32, attack="low_cost", burst_start=0.0, burst_end=0.0,
                 burst_mult=10.0, out=None, max_pending=60000, tag="",
                 start_delay=0.0, rotate_every=0.0, cohort=0):
        self.start_delay = start_delay
        self.host, self.port = host, port
        self.mode, self.qps, self.duration = mode, qps, duration
        self.users, self.seed = users, seed
        self.n_conn = n_conn
        self.attack = attack
        self.rotate_every = rotate_every
        self.cohort = cohort
        self.cohort_idx = 0
        self.burst_start, self.burst_end, self.burst_mult = \
            burst_start, burst_end, burst_mult
        self.out = out
        self.max_pending = max_pending
        self.tag = tag
        self.rng = random.Random(seed)
        self.pending = {}
        self.records = []
        self.sent = 0
        self.notsent = 0
        self.qid = 0
        self.writers = []
        self.pool = None

    # ------------------------------------------------------------------
    def uid(self, el=0.0):
        """Issuing identity.

        With ``rotate_every`` set, the attacker identities are used in
        disjoint cohorts of ``cohort`` that change every ``rotate_every``
        seconds.  Each identity is therefore active only briefly and its
        sliding window never accumulates the sustained rate that per-identity
        detection looks for -- the adaptive adversary of Scenario E10.
        """
        if self.mode == "attack":
            if self.cohort > 0 and self.rotate_every > 0:
                k = int(el // self.rotate_every)
                self.cohort_idx = (self.cohort_idx + 1) % self.cohort
                i = (k * self.cohort + self.cohort_idx) % self.users
                return "atk%03d" % (1 + i)
            return "atk%03d" % self.rng.randint(1, self.users)
        if self.mode == "olap":
            return "an%03d" % self.rng.randint(1, self.users)
        return "u%05d" % self.rng.randint(1, self.users)

    def next_sql(self):
        if self.mode == "attack":
            pool = workload.attack_templates(self.attack)
        elif self.mode == "olap":
            pool = workload.OLAP
        else:
            pool = workload.OLTP
        name, fn = self.rng.choice(pool)
        return name, workload.adapt(fn(self.rng))

    def rate_at(self, t):
        if self.mode == "burst" and self.burst_end > self.burst_start:
            if self.burst_start <= t < self.burst_end:
                return self.qps * self.burst_mult
        return self.qps

    # ------------------------------------------------------------------
    async def reader(self, reader):
        while True:
            try:
                line = await reader.readline()
            except Exception:
                break
            if not line:
                break
            try:
                r = json.loads(line)
            except Exception:
                continue
            qid = r["qid"]
            p = self.pending.pop(qid, None)
            if p is None:
                continue
            r["t_send"] = p[0]
            r["e2e_ms"] = (time.time() - p[0]) * 1000.0
            r["atk"] = p[1]
            r["uid"] = p[2]
            r["tpl"] = p[3]
            self.records.append(r)

    async def run(self):
        conns = []
        for _ in range(self.n_conn):
            try:
                r, w = await asyncio.open_connection(self.host, self.port)
            except Exception as e:
                print("[client] connect failed: %s" % e, file=sys.stderr)
                raise
            conns.append((r, w))
            self.writers.append(w)
            asyncio.ensure_future(self.reader(r))

        loop = asyncio.get_event_loop()
        if self.start_delay > 0:
            await asyncio.sleep(self.start_delay)
        t0 = loop.time()
        start_wall = time.time()
        next_idx = 0

        while True:
            await asyncio.sleep(0.005)
            now = loop.time()
            el = now - t0
            if el >= self.duration:
                break
            # open loop: number of requests that *should* have been sent
            want = self._integral(el)
            while self.sent < want:
                if len(self.pending) >= self.max_pending:
                    self.notsent += 1
                    self.sent += 1
                    continue
                uid = self.uid(el)
                tpl, sql = self.next_sql()
                self.qid += 1
                qid = self.qid
                msg = json.dumps({"qid": qid, "uid": uid, "sql": sql,
                                  "ts": time.time(),
                                  "atk": 1 if self.mode == "attack" else 0})
                w = self.writers[next_idx % len(self.writers)]
                next_idx += 1
                try:
                    w.write((msg + "\n").encode())
                except Exception:
                    pass
                self.pending[qid] = (time.time(),
                                     1 if self.mode == "attack" else 0,
                                     uid, tpl)
                self.sent += 1

        # graceful drain
        for w in self.writers:
            try:
                await w.drain()
            except Exception:
                pass
        await asyncio.sleep(min(30.0, 5.0))
        for w in self.writers:
            try:
                w.close()
            except Exception:
                pass

        self.dump(start_wall)

    def _integral(self, el):
        """Number of requests that should have been issued by elapsed `el`."""
        if self.mode == "burst" and self.burst_end > self.burst_start:
            b0, b1 = self.burst_start, self.burst_end
            if el <= b0:
                return self.qps * el
            if el < b1:
                return self.qps * b0 + self.qps * self.burst_mult * (el - b0)
            return (self.qps * b0 + self.qps * self.burst_mult * (b1 - b0)
                    + self.qps * (el - b1))
        return self.qps * el

    def dump(self, start_wall):
        os.makedirs(os.path.dirname(self.out) or ".", exist_ok=True)
        with open(self.out, "w") as f:
            f.write(json.dumps({"meta": {
                "mode": self.mode, "tag": self.tag, "qps": self.qps,
                "users": self.users, "attack": self.attack,
                "duration": self.duration, "sent": self.sent,
                "notsent": self.notsent,
                "start": start_wall,
                "burst": [self.burst_start, self.burst_end, self.burst_mult],
                "rotate_every": self.rotate_every, "cohort": self.cohort,
            }}) + "\n")
            for r in self.records:
                f.write(json.dumps(r) + "\n")
        print("[client] %-8s sent=%d recv=%d notsent=%d -> %s"
              % (self.mode, self.sent, len(self.records), self.notsent, self.out),
              flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=9100)
    ap.add_argument("--mode", default="oltp")
    ap.add_argument("--qps", type=float, default=100)
    ap.add_argument("--duration", type=float, default=60)
    ap.add_argument("--users", type=int, default=200)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--conn", type=int, default=32)
    ap.add_argument("--attack", default="low_cost")
    ap.add_argument("--burst-start", type=float, default=0.0)
    ap.add_argument("--burst-end", type=float, default=0.0)
    ap.add_argument("--burst-mult", type=float, default=10.0)
    ap.add_argument("--out", required=True)
    ap.add_argument("--tag", default="")
    ap.add_argument("--start-delay", type=float, default=0.0)
    ap.add_argument("--rotate-every", type=float, default=0.0)
    ap.add_argument("--cohort", type=int, default=0)
    a = ap.parse_args()

    d = Driver(a.host, a.port, a.mode, a.qps, a.duration, a.users, a.seed,
               a.conn, a.attack, a.burst_start, a.burst_end, a.burst_mult,
               a.out, tag=a.tag, start_delay=a.start_delay,
               rotate_every=a.rotate_every, cohort=a.cohort)
    asyncio.run(d.run())


if __name__ == "__main__":
    main()
