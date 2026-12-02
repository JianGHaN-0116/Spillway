"""Run paired, read-only mixed-workload admission trials on local PostgreSQL."""

import argparse
import csv
import ctypes as c
import json
import math
import os
import random
import statistics
import sys
import time
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dbdefense.scheduler import Item, Scheduler  # noqa: E402

SLOTS = 8
WAIT_LIMIT = 0.5
DURATION = 2.4
ROWS = 360_000
SEEDS = (100, 200, 300)
POLICIES = ("fifo", "sjf", "adaptive_slots", "slo_gate", "bouncer",
            "spillway_dispatch", "spillway_core")


class Postgres:
    def __init__(self, libpq, port):
        self.dll_directory = os.add_dll_directory(str(libpq.parent)) if os.name == "nt" else None
        self.lib = c.CDLL(str(libpq))
        for name, args, result in (
            ("PQconnectdb", [c.c_char_p], c.c_void_p),
            ("PQstatus", [c.c_void_p], c.c_int),
            ("PQerrorMessage", [c.c_void_p], c.c_char_p),
            ("PQexec", [c.c_void_p, c.c_char_p], c.c_void_p),
            ("PQresultStatus", [c.c_void_p], c.c_int),
            ("PQgetvalue", [c.c_void_p, c.c_int, c.c_int], c.c_char_p),
            ("PQclear", [c.c_void_p], None),
            ("PQfinish", [c.c_void_p], None),
        ):
            func = getattr(self.lib, name)
            func.argtypes, func.restype = args, result
        self.dsn = f"host=127.0.0.1 port={port} user=bench dbname=postgres".encode()

    def open(self):
        connection = self.lib.PQconnectdb(self.dsn)
        if self.lib.PQstatus(connection) != 0:
            error = self.lib.PQerrorMessage(connection).decode(errors="replace")
            self.lib.PQfinish(connection)
            raise RuntimeError(error)
        return connection

    def sql(self, connection, query, read_json=False):
        start = time.perf_counter()
        result = self.lib.PQexec(connection, query.encode())
        try:
            if not result or self.lib.PQresultStatus(result) not in (1, 2):
                raise RuntimeError(self.lib.PQerrorMessage(connection).decode(errors="replace"))
            if read_json:
                return json.loads(self.lib.PQgetvalue(result, 0, 0))
            return time.perf_counter() - start
        finally:
            if result:
                self.lib.PQclear(result)

    def setup(self):
        connection = self.open()
        try:
            self.sql(connection, f"""CREATE TABLE IF NOT EXISTS spillway_live_sales AS
                SELECT i AS id, i % 1000 AS customer, i % 100 AS category,
                       (i * 23) % 10000 AS cents
                FROM generate_series(1, {ROWS}) AS i""")
            self.sql(connection, "CREATE UNIQUE INDEX IF NOT EXISTS spillway_live_sales_id "
                                 "ON spillway_live_sales(id)")
            self.sql(connection, "ANALYZE spillway_live_sales")
        finally:
            self.lib.PQfinish(connection)


@dataclass(frozen=True)
class Query:
    at: float
    analytical: bool
    parameter: int
    identity: int = 0

    @property
    def sql(self):
        if self.analytical:
            return ("SELECT customer, sum(cents) FROM spillway_live_sales "
                    f"WHERE category >= {self.parameter} GROUP BY customer")
        return f"SELECT cents FROM spillway_live_sales WHERE id = {self.parameter}"

    @property
    def target(self):
        return .4 if self.analytical else .05


def calibrate(db, connection):
    # A different seed supplies isolated service-time estimates before evaluation.
    rng = random.Random(42)
    return {analytical: [
        db.sql(connection, Query(0, analytical,
                                 rng.randrange(30) if analytical else rng.randint(1, ROWS)).sql)
        for _ in range(12)] for analytical in (False, True)}


def workload(seed, scenario, costs):
    rng = random.Random(seed)
    trace = []
    for analytical, rate in ((False, 350), (True, min(650, 0.6 * SLOTS / costs[True]))):
        count = round(rate * DURATION)
        for i in range(count):
            at = DURATION * (i + rng.random()) / count
            if scenario == "burst" and analytical:
                at = DURATION * .3 + at * .35
            parameter = rng.randrange(30) if analytical else rng.randint(1, ROWS)
            identity = i % (24 if analytical else 400) + (400 if analytical else 0)
            trace.append(Query(at, analytical, parameter, identity))
    return sorted(trace, key=lambda q: q.at)


def planner_costs(db, connection):
    scores = {}
    for analytical in (False, True):
        parameters = range(30) if analytical else (1,)
        for parameter in parameters:
            query = Query(0, analytical, parameter)
            root = db.sql(connection, "EXPLAIN (FORMAT JSON) " + query.sql, read_json=True)[0]["Plan"]
            stack = [(root, 1)]
            scan_rows = max_rows = max_depth = 0
            while stack:
                node, depth = stack.pop()
                rows = node["Plan Rows"]
                max_rows = max(max_rows, rows)
                max_depth = max(max_depth, depth)
                if node["Node Type"] == "Seq Scan":
                    scan_rows += rows
                stack.extend((child, depth + 1) for child in node.get("Plans", []))
            scores[analytical, parameter] = (
                .5 * math.log1p(root["Total Cost"]) + .3 * math.log1p(scan_rows)
                + .2 * math.log1p(max_rows * max_depth))
    return scores


class CoreAdmission:
    """Adapt the paper's core admission path to the shared benchmark harness."""

    @staticmethod
    def fit(trace, scores):
        from dbdefense.behavior import UserWindow
        from dbdefense.detection import IsolationForestDetector, RiskEngine
        from dbdefense.features import Normalizer, behavior_vector

        normalizer = Normalizer()
        windows, features = {}, []
        for query in trace:
            user = windows.setdefault(query.identity, UserWindow(query.at))
            cost = scores[query.analytical, query.parameter if query.analytical else 1]
            user.push(query.at, str(query.analytical), cost, ("sales",), False, True)
            features.append(user.features(query.at))
        # Keep the configured planner scale. Fit the behavior references only.
        normalizer.ref.update(cost_ref=14.0, qps_ref=statistics.quantiles(
            [f["qps"] for f in features], n=20)[-1], cost_rate_ref=statistics.quantiles(
            [f["cost_rate"] for f in features], n=20)[-1])
        detector = IsolationForestDetector()
        detector.fit([behavior_vector(f, normalizer) for f in features])
        return RiskEngine(detector=detector, norm=normalizer)

    def __init__(self, engine, scores, scheduler):
        from dbdefense.behavior import UserWindow
        from dbdefense.controller import AdaptiveController
        from dbdefense.features import behavior_vector

        self.engine, self.scores, self.scheduler = engine, scores, scheduler
        self.users, self.buckets = {}, {}
        self.cached, self.pending = {}, {}
        self.bands = Counter()
        self.rejected = 0
        self.low = self.arrivals = 0
        self.feedback = AdaptiveController(self, scheduler)
        self.last_rescore = time.monotonic()
        initial_vectors = []
        for (analytical, _), cost in scores.items():
            user = UserWindow(0)
            user.push(0, str(analytical), cost, ("sales",), False, True)
            initial_vectors.append(behavior_vector(user.features(0), engine.norm))
        self.cold_scores = dict(zip(map(tuple, initial_vectors),
                                    engine.detector.score_batch(initial_vectors)))

    def tick(self):
        self.feedback.tick()
        now = time.monotonic()
        if self.pending and now - self.last_rescore >= .25:
            identities = list(self.pending)
            scores = self.engine.detector.score_batch([self.pending[u] for u in identities])
            self.cached.update(zip(identities, scores))
            self.last_rescore = now
            self.pending.clear()

    def snapshot(self):
        return {"active_conn": self.scheduler.total_inflight,
                "px_util": self.scheduler.util(),
                "px_flagged": self.low / max(1, self.arrivals)}

    def admit(self, query, start):
        from dbdefense import config
        from dbdefense.behavior import UserWindow
        from dbdefense.controller import TokenBucket
        from dbdefense.features import behavior_vector

        ts = start + query.at
        cost = self.scores[query.analytical, query.parameter if query.analytical else 1]
        user = self.users.setdefault(query.identity, UserWindow(ts))
        user.push(ts, str(query.analytical), cost, ("sales",), False, True)
        features = user.features(ts)
        features["trust"] = user.trust
        vector = behavior_vector(features, self.engine.norm)
        if query.identity not in self.cached:
            anomaly = self.cold_scores.get(tuple(vector))
            self.cached[query.identity] = (
                self.engine.anomaly(features, None) if anomaly is None else anomaly)
        self.pending[query.identity] = vector
        result = self.engine.evaluate(None, cost, features, self.snapshot(),
                                      anomaly=self.cached[query.identity])
        risk = result["risk"]
        band = "H" if risk < config.THETA_LOW else "M" if risk < config.THETA_HIGH else "L"
        self.arrivals += 1
        self.bands[band] += 1
        self.low += band == "L"
        admitted = True
        if band != "H":
            rate = config.IDQPS_MIN + (config.IDQPS_MAX - config.IDQPS_MIN) * user.trust ** 2
            bucket = self.buckets.get(query.identity)
            if bucket is None:
                bucket = self.buckets[query.identity] = TokenBucket(rate, max(1, 2 * rate))
            else:
                bucket.set_rate(rate)
            admitted = bucket.take()
            if admitted and band == "L" and user.trust < config.TRUST_GATE:
                admitted = self.feedback.admit_low()
        user.trust = self.engine.trust_update(user.trust, result["behavior_raw"])
        item = Item(cost_score=result["cost_score"])
        if admitted and self.scheduler.enqueue_sync(item, band) == "admit":
            return item
        self.rejected += 1
        return None


def trial(db, connections, pool, policy, trace, costs, calibration, engine, scores):
    scheduler = Scheduler(C=SLOTS)
    core = CoreAdmission(engine, scores, scheduler) if policy == "spillway_core" else None
    pending, running, outcomes = [], {}, []
    idle = list(connections)
    next_request = 0
    slow_slots = SLOTS // 2
    next_adjustment = 0.1
    service_history = {cls: deque(samples, maxlen=128) for cls, samples in calibration.items()}
    clock = time.perf_counter
    start = clock()
    while next_request < len(trace) or pending or running:
        now = clock() - start
        if core:
            core.tick()
        for connection, (future, q, item) in list(running.items()):
            if future.done():
                service, finished = future.result()
                if policy == "bouncer":
                    service_history[q.analytical].append(service)
                outcomes.append((q, finished - start - q.at))
                if item is not None:
                    scheduler.complete(item)
                del running[connection]
                idle.append(connection)
        while next_request < len(trace) and trace[next_request].at <= now:
            q = trace[next_request]
            next_request += 1
            if core:
                item = core.admit(q, start)
                if item is None:
                    outcomes.append((q, math.inf))
                else:
                    pending.append((q, item))
                continue
            if policy == "bouncer":
                # Bouncer §3, Eqs. (2)–(4) and Algorithm 1. Use bounded
                # recent samples in place of the source's windowed histograms.
                means = {cls: statistics.mean(history) for cls, history in service_history.items()}
                wait = sum(means[p.analytical] for p, _ in pending) / SLOTS
                samples = sorted(service_history[q.analytical])
                p50, p90 = (samples[math.ceil(p * len(samples)) - 1] for p in (.5, .9))
                if wait + p50 > q.target / 2 or wait + p90 > q.target:
                    outcomes.append((q, math.inf))
                    continue
            if policy == "slo_gate":
                work = sum(costs[p.analytical] for p, _ in pending)
                work += sum(costs[p.analytical] for _, p, _ in running.values())
                if work / SLOTS + costs[q.analytical] > q.target:
                    outcomes.append((q, math.inf))
                    continue
            pending.append((q, None))
        if policy == "adaptive_slots" and now >= next_adjustment:
            # Allocate slots from estimated queued work, keeping one per class.
            work = [sum(costs[k] for q, _ in pending if q.analytical == k)
                    for k in (False, True)]
            if sum(work):
                slow_slots = min(SLOTS - 1, max(1, round(SLOTS * work[1] / sum(work))))
            next_adjustment = now + .1
        survivors = []
        for q, item in pending:
            if now - q.at > WAIT_LIMIT:
                outcomes.append((q, math.inf))
                if item is not None:
                    scheduler.q[item.queue][item.cls].remove(item)
            else:
                survivors.append((q, item))
        pending = survivors
        if policy == "spillway_dispatch":
            for i, (q, item) in enumerate(pending):
                if item is None:
                    item = Item(cost_score=float(q.analytical))
                    if scheduler.enqueue_sync(item, "H") != "admit":
                        raise RuntimeError("Unexpected queue-depth limit")
                    pending[i] = (q, item)
        while idle and pending:
            if policy in ("spillway_dispatch", "spillway_core"):
                pick = scheduler._eligible()
                if pick is None:
                    break
                item = scheduler.q[pick[0]][pick[1]].popleft()
                index = next(i for i, (_, candidate) in enumerate(pending) if item is candidate)
                scheduler.inflight[pick[0]][pick[1]] += 1
                scheduler.total_inflight += 1
            elif policy == "sjf":
                index = min(range(len(pending)), key=lambda i: costs[pending[i][0].analytical])
            elif policy == "slo_gate":
                index = min(range(len(pending)), key=lambda i: pending[i][0].at + pending[i][0].target)
            elif policy == "adaptive_slots":
                n_slow = sum(q.analytical for _, q, _ in running.values())
                n_fast = len(running) - n_slow
                eligible = [i for i, (q, _) in enumerate(pending)
                            if (n_slow < slow_slots if q.analytical else n_fast < SLOTS - slow_slots)]
                index = eligible[0] if eligible else 0  # lend unused capacity
            else:
                index = 0
            q, item = pending.pop(index)
            connection = idle.pop()

            def execute(conn, request):
                elapsed = db.sql(conn, request.sql)
                return elapsed, clock()

            running[connection] = (pool.submit(execute, connection, q), q, item)
        if running or next_request < len(trace):
            time.sleep(.001)
    if len(outcomes) != len(trace):
        raise RuntimeError("Requests were lost from the accounting")
    result = {f"routed_{band}": core.bands[band] if core else "" for band in ("H", "M", "L")}
    result["core_rejected"] = core.rejected if core else ""
    for analytical, label in ((False, "oltp"), (True, "olap")):
        measured = [(q, delay) for q, delay in outcomes if q.analytical == analytical]
        result[f"{label}_offered"] = len(measured)
        result[f"{label}_completed"] = sum(math.isfinite(delay) for _, delay in measured)
        result[f"{label}_met_target"] = sum(delay <= q.target for q, delay in measured)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--libpq", type=Path, required=True)
    parser.add_argument("--port", type=int, default=55439)
    parser.add_argument("--output", type=Path, default=ROOT / "results/live_admission.csv")
    args = parser.parse_args()
    db = Postgres(args.libpq.resolve(), args.port)
    db.setup()
    connections = []
    try:
        for _ in range(SLOTS):
            connection = db.open()
            connections.append(connection)
            db.sql(connection, "SET max_parallel_workers_per_gather = 0")
            db.sql(connection, "SET default_transaction_read_only = on")
        calibration = calibrate(db, connections[0])
        costs = {cls: statistics.median(samples) for cls, samples in calibration.items()}
        scores = planner_costs(db, connections[0])
        engine = CoreAdmission.fit(workload(42, "steady", costs), scores)
        print(json.dumps({"standalone_seconds": costs}), flush=True)
        results = []
        with ThreadPoolExecutor(max_workers=SLOTS) as pool:
            for seed in SEEDS:
                for scenario in ("steady", "burst"):
                    trace = workload(seed, scenario, costs)
                    order = random.Random(seed + (scenario == "burst")).sample(POLICIES, len(POLICIES))
                    for policy in order:
                        result = dict(seed=seed, scenario=scenario, policy=policy,
                                      fast_estimate_ms=1000 * costs[False],
                                      slow_estimate_ms=1000 * costs[True],
                                      **trial(db, connections, pool, policy, trace, costs,
                                              calibration, engine, scores))
                        results.append(result)
                        print(json.dumps(result), flush=True)
    finally:
        for connection in connections:
            db.lib.PQfinish(connection)
    with args.output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(results[0]))
        writer.writeheader()
        writer.writerows(results)


if __name__ == "__main__":
    main()
