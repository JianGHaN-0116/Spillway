"""Reconcile per-request logs for the benign TCP admission benchmark.

Call ``audit(plan, client, proxy)``. Times and percentiles are seconds. Run this
module directly for a stdlib self-test. This module does not run the benchmark.
"""

import math
from collections import Counter

_PROXY_STATUSES = ("ok", "rejected", "queue_timeout", "statement_timeout", "other_error")
_CLIENT_STATUSES = _PROXY_STATUSES + ("client_timeout", "unsent")
_PROXY_TIMES = ("received", "decided", "enqueued", "dispatched", "db_returned", "responded")
_PHASES = tuple(zip(_PROXY_TIMES, _PROXY_TIMES[1:])) + (("received", "responded"),)
_PROXY_REQUIRED = {
    "ok": _PROXY_TIMES,
    "statement_timeout": _PROXY_TIMES,
    "queue_timeout": ("received", "decided", "enqueued", "responded"),
    "rejected": ("received", "decided", "responded"),
    "other_error": ("received", "responded"),
}
_PROXY_FORBIDDEN = {
    "rejected": ("enqueued", "dispatched", "db_returned"),
    "queue_timeout": ("dispatched", "db_returned"),
}


def _number(value):
    if type(value) not in (int, float):
        return None
    try:
        result = float(value)
    except OverflowError:
        return None
    return result if math.isfinite(result) and result >= 0 else None


def _nearest_rank(sorted_values, percentile):
    return sorted_values[(len(sorted_values) * percentile + 99) // 100 - 1] if sorted_values else None


def _index(name, rows, required, errors, invalid_ids):
    indexed = {}
    for n, row in enumerate(rows):
        if not isinstance(row, dict) or type(row.get("id")) not in (str, int):
            errors.append(f"{name}[{n}]: expected a dict with integer or string id")
            continue
        key = row["id"]
        if key in indexed:
            errors.append(f"{name}[{n}]: duplicate id {key!r}")
            invalid_ids.add(key)
            continue
        indexed[key] = row
        missing = set(required) - row.keys()
        if missing:
            errors.append(f"{name} id {key!r}: missing fields {', '.join(sorted(missing))}")
            invalid_ids.add(key)
    return indexed


def _summarize(observations):
    counts = dict.fromkeys(_CLIENT_STATUSES, 0)
    sent = 0
    rtt, scheduled = [], []
    timely, timely_scheduled = 0, 0
    for status, was_sent, latency, schedule_latency, within_target, within_schedule in observations:
        sent += was_sent
        if status in counts:
            counts[status] += 1
        if latency is not None:
            rtt.append(latency)
            timely += within_target
        if schedule_latency is not None:
            scheduled.append(schedule_latency)
            timely_scheduled += within_schedule
    sent_counts = {key: 0 for key in counts}
    for status, was_sent, *_ in observations:
        if was_sent and status in sent_counts:
            sent_counts[status] += 1
    outcomes = {"success": len(rtt), "within_target": timely,
                "within_target_from_schedule": timely_scheduled}

    def rates(numerator, denominator):
        return {k: v / denominator if denominator else None for k, v in numerator.items()}

    planned = len(observations)
    return {
        "planned": planned,
        "sent": sent,
        "unsent": counts["unsent"],
        **outcomes,
        "status_counts": counts,
        "by_plan": rates({**counts, **outcomes, "sent": sent}, planned),
        "by_sent": rates({**sent_counts, **outcomes}, sent),
        "success_p99": _nearest_rank(sorted(rtt), 99),
        "schedule_success_p99": _nearest_rank(sorted(scheduled), 99),
    }


def audit(plan, client, proxy, *, send_lag_limit=0.015, send_lag_fraction=0.01) -> dict:
    """Return reconciliation errors, schedule verdict and descriptive statistics.

    The plan and client must share a local zero for schedule metrics; the proxy
    has its own monotonic clock. ``within_target`` measures from send time, and
    ``within_target_from_schedule`` from planned time. Only reconciled, verified
    successes enter latency samples; counts of reported statuses are diagnostic
    even if the report is invalid. An empty denominator/sample produces None.

    The schedule fails when the fraction of planned requests with no send or
    an absolute send deviation greater than send_lag_limit exceeds
    send_lag_fraction. ``errors`` reports record-level issues separately.
    """
    limit, fraction = _number(send_lag_limit), _number(send_lag_fraction)
    if limit is None or fraction is None or fraction > 1:
        raise ValueError("send_lag_limit must be finite and nonnegative; send_lag_fraction must be in [0, 1]")

    errors, invalid_ids = [], set()
    plans = _index("plan", plan, ("at", "analytical", "parameter", "identity", "target"), errors, invalid_ids)
    clients = _index("client", client, ("status", "sent", "received", "verified"), errors, invalid_ids)
    proxies = _index("proxy", proxy, ("status", *_PROXY_TIMES, "band", "gate"), errors, invalid_ids)
    observations = {name: [] for name in ("all", "analytical", "transactional")}
    phases = {f"{a}_to_{b}": [] for a, b in _PHASES}
    phases["queue_timeout_wait"] = []
    bands, gates, stage_counts, reported_gate_counts = Counter(), Counter(), Counter(), Counter()
    late = early = no_send = deviations = 0

    for name, indexed in (("client", clients), ("proxy", proxies)):
        for key in indexed:
            if key not in plans:
                errors.append(f"{name} id {key!r}: extra record (not in plan)")

    def error(source, key, message):
        errors.append(f"{source} id {key!r}: {message}")
        invalid_ids.add(key)

    def number(row, field, source, key, nullable=False):
        if field not in row or (nullable and row[field] is None):
            return None
        value = _number(row[field])
        if value is None:
            error(source, key, f"{field} must be finite and nonnegative" + (" or None" if nullable else ""))
        return value

    for key, p in plans.items():
        c, x = clients.get(key), proxies.get(key)
        at = number(p, "at", "plan", key)
        target = number(p, "target", "plan", key)
        analytical = p.get("analytical")
        if type(analytical) is not bool:
            error("plan", key, "analytical must be bool")

        status = sent = received = None
        if c is None:
            error("client", key, "missing record")
        else:
            status = c.get("status")
            if status not in _CLIENT_STATUSES:
                error("client", key, f"invalid status {status!r}")
                status = None
            sent = number(c, "sent", "client", key, nullable=True)
            received = number(c, "received", "client", key, nullable=True)
            if type(c.get("verified")) is not bool:
                error("client", key, "verified must be bool")
            if status == "ok" and c.get("verified") is not True:
                error("client", key, "ok requires verified=True")
            if status == "unsent":
                if c.get("sent") is not None or c.get("received") is not None:
                    error("client", key, "unsent requires sent=received=None")
            elif status is not None and sent is None:
                error("client", key, f"{status} requires sent")
            if status in ("ok", "rejected", "queue_timeout", "statement_timeout") and received is None:
                error("client", key, f"{status} requires a complete received frame")
            if status == "client_timeout" and c.get("received") is not None:
                error("client", key, "client_timeout requires received=None")
            if received is not None and (sent is None or received < sent):
                error("client", key, "received requires sent <= received")

        if sent is None:
            no_send += 1
        elif at is not None:
            is_late, is_early = sent > at + limit, sent < at - limit
            late += is_late
            early += is_early
            deviations += is_late or is_early

        xt = {}
        metadata_counts = {}
        ps = None
        if status == "unsent":
            if x is not None:
                error("proxy", key, "extra record for unsent request")
        elif x is None:
            error("proxy", key, "missing terminal record")
        else:
            ps = x.get("status")
            xt = {f: number(x, f, "proxy", key, nullable=True) for f in _PROXY_TIMES}
            if ps not in _PROXY_STATUSES:
                error("proxy", key, f"invalid status {ps!r}")
                ps = None
            else:
                for field in _PROXY_REQUIRED[ps]:
                    if xt[field] is None:
                        error("proxy", key, f"{ps} requires {field}")
                for field in _PROXY_FORBIDDEN.get(ps, ()):
                    if x.get(field) is not None:
                        error("proxy", key, f"{ps} requires {field}=None")
                if status is not None and status not in ("client_timeout", "other_error", ps):
                    error("client/proxy", key, f"status mismatch: client={status}, proxy={ps}")
            observed = [(f, xt[f]) for f in _PROXY_TIMES if xt[f] is not None]
            for (a, ta), (b, tb) in zip(observed, observed[1:]):
                if ta > tb:
                    error("proxy", key, f"{a} > {b}")
            for a, b in (("decided", "enqueued"), ("enqueued", "dispatched"), ("dispatched", "db_returned")):
                if xt[a] is None and xt[b] is not None:
                    error("proxy", key, f"{b} requires {a}")
            for field in ("band", "gate"):
                value = x.get(field)
                if value is not None and not isinstance(value, str):
                    error("proxy", key, f"{field} must be a string or None")
            if ps == "rejected" and not x.get("gate"):
                error("proxy", key, "rejected requires a nonempty gate")
            for field in ("stage_counts", "gate_counts"):
                value = x.get(field)
                if value is None:
                    continue
                if not isinstance(value, dict) or any(not isinstance(k, str) or type(v) is not int or v < 0
                                                      for k, v in value.items()):
                    error("proxy", key, f"{field} must map strings to nonnegative integers")
                else:
                    metadata_counts[field] = value

        rtt = from_schedule = None
        timely = timely_from_schedule = False
        if key not in invalid_ids:
            if status == "ok":
                rtt = received - sent
                timely = received <= sent + target
                if received >= at:
                    from_schedule = received - at
                    timely_from_schedule = received <= at + target
            if ps is not None:
                for a, b in _PHASES:
                    if xt[a] is not None and xt[b] is not None:
                        phases[f"{a}_to_{b}"].append(xt[b] - xt[a])
                if ps == "queue_timeout":
                    phases["queue_timeout_wait"].append(xt["responded"] - xt["enqueued"])
                if x["band"] is not None:
                    bands[x["band"]] += 1
                if x["gate"] is not None:
                    gates[x["gate"]] += 1
                stage_counts.update(metadata_counts.get("stage_counts", {}))
                reported_gate_counts.update(metadata_counts.get("gate_counts", {}))
        obs = (status, sent is not None, rtt, from_schedule, timely, timely_from_schedule)
        observations["all"].append(obs)
        if type(analytical) is bool:
            observations["analytical" if analytical else "transactional"].append(obs)

    planned = len(plans)
    violations = deviations + no_send
    violation_fraction = violations / planned if planned else None
    schedule = {"valid": violation_fraction is None or violation_fraction <= fraction,
                "planned": planned, "late": late, "early": early, "unsent": no_send,
                "over_limit": deviations, "violations": violations,
                "violation_fraction": violation_fraction,
                "send_lag_limit": limit, "send_lag_fraction": fraction}
    stages = {}
    for name, values in phases.items():
        values.sort()
        stages[name] = {"count": len(values), "p50": _nearest_rank(values, 50), "p99": _nearest_rank(values, 99)}
    return {"valid": not errors and schedule["valid"], "reconciled": not errors, "errors": errors,
            "categories": {name: _summarize(rows) for name, rows in observations.items()},
            "schedule": schedule,
            "proxy": {"stages": stages, "band_counts": dict(bands), "gate_counts": dict(gates),
                      "stage_counts": dict(stage_counts), "reported_gate_counts": dict(reported_gate_counts)}}


def _self_test():
    import json
    import unittest

    class AuditTests(unittest.TestCase):
        def setUp(self):
            self.p = [dict(id=i, at=1.0, analytical=i % 2 == 0, parameter=i, identity=0, target=0.125)
                      for i in range(4)]
            self.c = [dict(id=0, status="ok", sent=1.0, received=1.125, verified=True),
                      dict(id=1, status="rejected", sent=1.0, received=1.0625, verified=False),
                      dict(id=2, status="client_timeout", sent=1.0, received=None, verified=False),
                      dict(id=3, status="unsent", sent=None, received=None, verified=False)]
            self.x = [dict(id=0, status="ok", received=1000.0, decided=1000.125, enqueued=1000.25,
                           dispatched=1000.5, db_returned=1000.75, responded=1001.0, band="a", gate=None),
                      dict(id=1, status="rejected", received=1002.0, decided=1002.125, enqueued=None,
                           dispatched=None, db_returned=None, responded=1002.25, band=None, gate="capacity")]
            self.x.append(dict(self.x[0], id=2, status="statement_timeout", band="b", stage_counts={"db": 1}))

        def test_counts_and_independent_clocks(self):
            report = audit(self.p, self.c, self.x, send_lag_fraction=0.25)
            self.assertTrue(report["valid"], report["errors"])
            a = report["categories"]["all"]
            self.assertEqual((a["planned"], a["sent"], a["success"], a["within_target"]), (4, 3, 1, 1))
            self.assertEqual((a["by_plan"]["success"], a["by_sent"]["success"]), (0.25, 1 / 3))
            self.assertEqual(a["success_p99"], 0.125)
            self.assertEqual(report["proxy"]["stages"]["received_to_responded"], {"count": 3, "p50": 1.0, "p99": 1.0})
            self.assertEqual(report["proxy"]["gate_counts"], {"capacity": 1})
            self.assertEqual(report["proxy"]["stage_counts"], {"db": 1})
            self.assertEqual(report["schedule"]["violations"], 1)
            json.dumps(report, allow_nan=False)

        def test_invalid_rows_do_not_enter_samples(self):
            self.c[0]["verified"] = False
            self.x[2]["responded"] = None
            self.x.append(dict(self.x[1]))
            report = audit(self.p, self.c, self.x)
            self.assertFalse(report["reconciled"])
            self.assertEqual(len(report["errors"]), 3)
            self.assertIsNone(report["categories"]["all"]["success_p99"])
            self.assertEqual(report["proxy"]["stages"]["received_to_responded"]["count"], 0)

        def test_lag_gate_and_separate_latency(self):
            self.c[0].update(sent=1.0625, received=1.1875)
            report = audit(self.p, self.c, self.x)
            self.assertTrue(report["reconciled"])
            self.assertFalse(report["valid"])
            self.assertEqual(report["schedule"]["violation_fraction"], 0.5)
            self.assertEqual(report["categories"]["all"]["within_target_from_schedule"], 0)
            self.assertEqual(report["categories"]["all"]["within_target"], 1)

        def test_missing_even_after_timeout_and_extra_after_unsent(self):
            self.x[2]["id"] = 3
            report = audit(self.p, self.c, self.x)
            self.assertIn("proxy id 2: missing terminal record", report["errors"])
            self.assertIn("proxy id 3: extra record for unsent request", report["errors"])

        def test_mismatched_status_and_reversed_proxy_times(self):
            self.c[1]["status"] = "queue_timeout"
            self.x[0]["db_returned"] = 1000.375
            report = audit(self.p, self.c, self.x, send_lag_fraction=0.25)
            self.assertFalse(report["reconciled"])
            self.assertIn("client/proxy id 1: status mismatch: client=queue_timeout, proxy=rejected", report["errors"])
            self.assertIn("proxy id 0: dispatched > db_returned", report["errors"])
            self.assertIsNone(report["categories"]["all"]["success_p99"])
            self.assertEqual(report["proxy"]["stages"]["received_to_responded"]["count"], 1)

        def test_empty_and_nearest_rank(self):
            self.assertIsNone(audit([], [], [])["categories"]["all"]["by_sent"]["success"])
            self.assertEqual(_nearest_rank(list(range(1, 101)), 99), 99)
            self.assertEqual(_nearest_rank([1, 2], 50), 1)

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(AuditTests)
    raise SystemExit(not unittest.TextTestRunner().run(suite).wasSuccessful())


if __name__ == "__main__":
    _self_test()
