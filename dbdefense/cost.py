"""Query-cost feature extraction  (F_c)  from the DBMS planner.

`EXPLAIN` is issued once per query template and refreshed periodically in
a background thread, so the hot path never blocks on the planner.  This
mirrors a real deployment where the cost catalogue is maintained
asynchronously.  The engine-specific plan parsing lives in ``db.py``
(PostgreSQL JSON plans and MySQL ``EXPLAIN FORMAT=JSON`` plans are folded
into the same accumulator).
"""
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import config, db

# composite cost weights: planner cost dominates, scan volume and join
# fan-out refine it.
ALPHA, BETA, GAMMA = 0.50, 0.30, 0.20


class _Bucket:
    """Thread-safe token bucket."""

    def __init__(self, rate, capacity=None):
        self.rate = float(rate)
        self.capacity = float(capacity if capacity is not None
                              else max(1.0, self.rate))
        self.tokens = self.capacity
        self.last = time.monotonic()
        self.lock = threading.Lock()

    def take(self, n=1.0):
        with self.lock:
            now = time.monotonic()
            self.tokens = min(self.capacity,
                              self.tokens + (now - self.last) * self.rate)
            self.last = now
            if self.tokens >= n:
                self.tokens -= n
                return True
            return False


_empty_acc = db._empty_acc


def composite(acc):
    """Scalar cost proxy combining planner cost, scan volume and fan-out."""
    return (ALPHA * math.log1p(acc["total_cost"])
            + BETA * math.log1p(acc["seq_rows"])
            + GAMMA * math.log1p(acc["max_rows"] * max(1, acc["depth"])))


class CostModel:
    def __init__(self, dsn, refresh_interval=2.0, max_workers=2,
                 explain_qps=None):
        self.dsn = dsn
        self.local = threading.local()
        self.cache = {}
        self.last_refresh = {}
        self.refresh_interval = refresh_interval
        self.lock = threading.Lock()
        self.pool = ThreadPoolExecutor(max_workers=max_workers)
        self._pending = set()
        # Bound planner calls. Unknown structures are scored conservatively
        # until their single background EXPLAIN completes.
        self.budget = _Bucket(explain_qps if explain_qps is not None
                              else config.EXPLAIN_QPS_MAX)
        self.n_skip = 0            # explanations refused for budget reasons
        self._fallback = None      # cached conservative score
        self._fallback_n = -1
        self.n_explain = 0
        self.explain_ms = 0.0

    # ------------------------------------------------------------------
    def _conn(self):
        c = getattr(self.local, "conn", None)
        if c is None:
            c = db.connect()
            self.local.conn = c
        return c

    def explain(self, sql):
        t0 = time.perf_counter()
        try:
            acc = db.explain(self._conn(), sql)
            acc["ok"] = 1
        except Exception:
            acc = _empty_acc()
            acc["ok"] = 0
        acc["cost_raw"] = composite(acc)
        self.n_explain += 1
        self.explain_ms += (time.perf_counter() - t0) * 1000.0
        return acc

    def _seed(self, sql, tid):
        try:
            acc = self.explain(sql)
            with self.lock:
                self.cache[tid] = acc
                self.last_refresh[tid] = time.time()
            return acc
        finally:
            with self.lock:
                self._pending.discard(tid)

    def _schedule_seed(self, sql, tid):
        """Schedule one asynchronous planner call for a template.

        The request path deliberately returns a conservative fallback for an
        unseen template.  Waiting for EXPLAIN here would block the asyncio
        event loop and a background submission plus a synchronous call would
        execute the planner twice.
        """
        with self.lock:
            if tid in self._pending or tid in self.cache:
                return False
            self._pending.add(tid)
        try:
            self.pool.submit(self._seed, sql, tid)
            return True
        except Exception:
            with self.lock:
                self._pending.discard(tid)
            return False

    def fallback_raw(self):
        """Conservative cost for a structure we have not been able to plan.

        The 95th percentile of what we *do* know, i.e. an unknown statement is
        budgeted as if it were expensive until the planner says otherwise.
        Being wrong in this direction costs an operator nothing, while being
        wrong in the other direction spends capacity on an unvetted shape.
        """
        with self.lock:
            vals = sorted(v["cost_raw"] for v in self.cache.values()
                          if v.get("ok"))
            n = len(vals)
            if self._fallback is not None and n == self._fallback_n:
                return self._fallback
        if not vals:
            self._fallback = config.COST_REF
        else:
            self._fallback = vals[min(n - 1, int(0.95 * (n - 1)))]
        self._fallback_n = n
        return self._fallback

    def get(self, sql, tid):
        """Non-blocking: return the cached cost vector, refresh in background."""
        with self.lock:
            acc = self.cache.get(tid)
            pending = tid in self._pending
            due = False
            if acc is None:
                due = True
            elif time.time() - self.last_refresh.get(tid, 0) > self.refresh_interval:
                due = True
                self.last_refresh[tid] = time.time()
        if acc is not None:
            # Refreshes are rationed by the same budget as first contacts:
            # otherwise every *repeat* of a cached-but-stale template buys
            # another planner call, which is a second way for churn traffic to
            # turn the proxy into the bottleneck.
            if due:
                if self.budget.take():
                    try:
                        self.pool.submit(self._seed, sql, tid)
                    except Exception:
                        pass
                else:
                    self.n_skip += 1
            return acc
        # An unseen template.  Plan it only while the planner budget lasts;
        # beyond that the request is scored on the conservative fallback so
        # that the proxy's own planner work stays bounded under churn.
        if pending:
            return {"cost_raw": self.fallback_raw(), "ok": 0,
                    "unplanned": 1}
        if self.budget.take():
            self._schedule_seed(sql, tid)
            # The first request must not wait for the planner.  Treating an
            # unknown structure conservatively protects the DB while the
            # catalogue is populated in the background.
            return {"cost_raw": self.fallback_raw(), "ok": 0,
                    "unplanned": 1}
        self.n_skip += 1
        return {"cost_raw": self.fallback_raw(), "ok": 0, "unplanned": 1}

    # ------------------------------------------------------------------
    def prewarm(self, queries):
        """Explain a list of (sql, tid) pairs up-front."""
        for sql in queries:
            tid = None
            yield None  # placeholder, replaced by caller
