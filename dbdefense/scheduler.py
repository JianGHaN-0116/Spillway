"""Three-queue priority scheduler with cost-isolated concurrency control."""
import asyncio
import time
from collections import deque

from . import config

PRIOS = ("H", "M", "L")
CLASSES = ("fast", "slow")


class Item:
    __slots__ = ("qid", "sql", "uid", "sem", "cost_raw", "cost_score", "risk",
                 "comps", "t_arr", "t_start", "t_end", "status", "rows",
                 "queue", "cls", "writer", "is_attack", "template",
                 "rej_path", "prio_try", "db_ms", "t_submit", "t_thread")

    def __init__(self, **kw):
        for k in self.__slots__:
            setattr(self, k, kw.get(k))
        self.t_arr = kw.get("t_arr", time.time())
        self.status = "queued"
        self.rows = 0
        if self.rej_path is None:
            self.rej_path = ""
        if self.prio_try is None:
            self.prio_try = ""



class Scheduler:
    """H / M / L queues; each queue is split into a *fast* and a *slow*
    (expensive) sub-queue with its own concurrency budget, so that a handful
    of analytical queries can never monopolise the DBMS.
    """

    def __init__(self, C=None, reserve_h=None, reserve_m=None,
                 fast_share=None, cost_split=None):
        self.C = C or config.DB_CONCURRENCY
        self.reserve_h = reserve_h if reserve_h is not None else config.RESERVE_H
        self.reserve_m = reserve_m if reserve_m is not None else config.RESERVE_M
        self.fast_share = fast_share if fast_share is not None else config.FAST_SHARE
        self.cost_split = cost_split if cost_split is not None else config.COST_SPLIT
        self.cond = None                       # created lazily (needs a loop)
        self.q = {p: {c: deque() for c in CLASSES} for p in PRIOS}
        self.inflight = {p: {c: 0 for c in CLASSES} for p in PRIOS}
        self.depth_limit = {"H": config.QUEUE_DEPTH_H,
                            "M": config.QUEUE_DEPTH_M,
                            "L": config.QUEUE_DEPTH_L}
        self.total_inflight = 0
        self.n_admit = 0
        self.n_reject = 0
        self.n_timeout = 0
        self.n_dispatch = 0
        self.n_rej_depth = {}
        self.cost_isolation = True
        self.cap_l_override = None
        # Guarded mode lets established H traffic borrow otherwise idle slots
        # after its reservation is full. M/L traffic remains within reserve.
        self.borrow_trusted_only = False
        self.borrow_high_priority = False

    # ------------------------------------------------------------------
    def _ensure_cond(self):
        if self.cond is None:
            self.cond = asyncio.Condition()
        return self.cond

    def caps(self):
        cap_h = max(1, int(round(self.reserve_h * self.C)))
        cap_m = max(1, int(round(self.reserve_m * self.C)))
        if self.cap_l_override is not None:
            cap_l = int(self.cap_l_override)
        else:
            cap_l = max(config.CAP_L_MIN, self.C - cap_h - cap_m)
        out = {}
        for p, cap in (("H", cap_h), ("M", cap_m), ("L", cap_l)):
            if self.cost_isolation:
                f = max(1, int(round(self.fast_share * cap)))
                out[p] = {"fast": f, "slow": max(1, cap - f)}
            else:
                out[p] = {"fast": cap, "slow": cap}
        return out

    # ------------------------------------------------------------------
    def class_of(self, item):
        if not self.cost_isolation:
            return "fast"
        return "slow" if item.cost_score >= self.cost_split else "fast"

    def enqueue_sync(self, item, prio):
        """Called from the event loop: returns 'admit' | 'reject'."""
        cls = self.class_of(item)
        item.prio_try = prio
        q = self.q[prio][cls]
        if len(q) >= self.depth_limit[prio]:
            self.n_reject += 1
            item.rej_path = "depth_" + prio
            self.n_rej_depth[prio] = self.n_rej_depth.get(prio, 0) + 1
            return "reject"
        item.queue, item.cls = prio, cls
        q.append(item)
        self.n_admit += 1
        return "admit"

    # ------------------------------------------------------------------
    def _eligible(self):
        caps = self.caps()
        for p in PRIOS:
            for c in CLASSES:
                if self.q[p][c] and self.inflight[p][c] < caps[p][c] \
                        and self.total_inflight < self.C:
                    return p, c
        if self.borrow_high_priority and self.total_inflight < self.C:
            for c in CLASSES:
                if self.q["H"][c]:
                    return "H", c
        # work-conserving borrowing: only cheap queries may exceed their
        # reservation, and only when the DBMS still has spare concurrency
        if self.total_inflight < self.C:
            if self.borrow_trusted_only:
                if self.q["H"]["fast"]:
                    return "H", "fast"
            else:
                for p in PRIOS:
                    if self.q[p]["fast"]:
                        return p, "fast"
        return None

    async def pop_eligible(self):
        cond = self._ensure_cond()
        while True:
            async with cond:
                now = time.time()
                # drop stale items
                for p in PRIOS:
                    for c in CLASSES:
                        dq = self.q[p][c]
                        while dq and now - dq[0].t_arr > config.QUEUE_WAIT_TIMEOUT:
                            it = dq.popleft()
                            it.status = "timeout"
                            self.n_timeout += 1
                            asyncio.get_event_loop().create_task(
                                self._finish(it, "timeout"))
                pick = self._eligible()
                if pick is not None:
                    p, c = pick
                    it = self.q[p][c].popleft()
                    self.inflight[p][c] += 1
                    self.total_inflight += 1
                    self.n_dispatch += 1
                    return it
                # Wait for a state change, but never longer than a tick:
                # this makes the dispatcher robust against lost wakeups.
                try:
                    await asyncio.wait_for(cond.wait(), 0.005)
                except (asyncio.TimeoutError, TimeoutError):
                    pass

    # ------------------------------------------------------------------
    def complete(self, item):
        p, c = item.queue, item.cls
        if p in self.inflight and c in self.inflight[p]:
            self.inflight[p][c] = max(0, self.inflight[p][c] - 1)
            self.total_inflight = max(0, self.total_inflight - 1)

    async def notify(self):
        if self.cond is None:
            return
        async with self.cond:
            self.cond.notify_all()

    def notify_threadsafe(self, loop):
        cond = self.cond
        if cond is None:
            return

        def _n():
            async def go():
                async with cond:
                    cond.notify_all()
            asyncio.run_coroutine_threadsafe(go(), loop)
        try:
            _n()
        except Exception:
            pass

    async def _finish(self, item, status):
        item.status = status
        item.t_end = time.time()
        if item.writer is not None:
            try:
                item.writer(item)
            except Exception:
                pass

    # ------------------------------------------------------------------
    def depth(self, p):
        return sum(len(self.q[p][c]) for c in CLASSES)

    def depths(self):
        return {p: self.depth(p) for p in PRIOS}

    def inflights(self):
        return {p: sum(self.inflight[p][c] for c in CLASSES) for p in PRIOS}

    def util(self):
        return self.total_inflight / max(1, self.C)
