"""Per-user sliding-window behavioural features  (F_b)."""
import math
import time
from collections import Counter, deque

from . import config


def _entropy(counter, n):
    if n <= 0:
        return 0.0
    h = 0.0
    for v in counter.values():
        p = v / n
        if p > 0:
            h -= p * math.log(p)
    return h


class UserWindow:
    __slots__ = ("ev", "short_ev", "short_tid", "last_tid", "tid", "tbl",
                 "cost_sum", "n_err", "n_sens", "max_cost", "trust",
                 "stable_trust", "rate_ema", "last_ts", "seen", "total")

    def __init__(self, ts):
        self.ev = deque()          # (ts, tid, cost, tables, sensitive, ok)
        self.short_ev = deque()    # short-session evidence for churn
        self.short_tid = Counter()
        self.last_tid = None
        self.tid = Counter()
        self.tbl = Counter()
        self.cost_sum = 0.0
        self.n_err = 0
        self.n_sens = 0
        self.max_cost = 0.0
        self.trust = 0.5           # neutral prior for an unknown identity
        self.stable_trust = 0.5     # slow identity-level trust component
        self.rate_ema = 0.0        # long-term arrival rate (req/s)
        self.last_ts = ts
        self.seen = set()          # all templates ever seen (long term)
        self.total = 0

    # ------------------------------------------------------------------
    def push(self, ts, tid, cost, tables, sensitive, ok):
        n0 = len(self.ev)
        dt = ts - self.last_ts
        if dt > 0:
            inst = 1.0 / dt if dt < 5.0 else 0.0
            a = 1.0 - math.exp(-dt / 300.0)      # tau = 300 s
            self.rate_ema = (1 - a) * self.rate_ema + a * inst
            self.last_ts = ts
        self.ev.append((ts, tid, cost, tables, sensitive, ok))
        self.short_ev.append((ts, tid))
        self.short_tid[tid] += 1
        self.last_tid = tid
        self.tid[tid] += 1
        for t in tables:
            self.tbl[t] += 1
        self.cost_sum += cost
        self.max_cost = max(self.max_cost, cost)
        self.n_sens += 1 if sensitive else 0
        if not ok:
            self.n_err += 1
        self.seen.add(tid)
        self.total += 1
        self.evict(ts - config.WINDOW)
        short_until = ts - config.CHURN_SHORT_WINDOW
        while self.short_ev and self.short_ev[0][0] < short_until:
            _, old_tid = self.short_ev.popleft()
            self.short_tid[old_tid] -= 1
            if self.short_tid[old_tid] <= 0:
                del self.short_tid[old_tid]
        return len(self.ev) - n0

    def evict(self, until):
        ev = self.ev
        recompute = False
        while ev and ev[0][0] < until:
            ts, tid, cost, tables, sensitive, ok = ev.popleft()
            self.tid[tid] -= 1
            if self.tid[tid] <= 0:
                del self.tid[tid]
            for t in tables:
                self.tbl[t] -= 1
                if self.tbl[t] <= 0:
                    del self.tbl[t]
            self.cost_sum -= cost
            self.n_sens -= 1 if sensitive else 0
            if not ok:
                self.n_err -= 1
            if cost >= self.max_cost:
                recompute = True
        if recompute:
            self.max_cost = max((e[2] for e in ev), default=0.0)

    # ------------------------------------------------------------------
    def features(self, now):
        n = len(self.ev)
        # honest sliding-window rate: use the real span of the events that
        # are currently in the window (important during warm-up)
        if n:
            span = now - self.ev[0][0]
            w = min(config.WINDOW, max(1.0, span))
        else:
            w = max(1.0, config.WINDOW)
        qps = n / w
        n_tpl = len(self.tid)
        H = _entropy(self.tid, n)
        Hn = H / math.log(max(2, n_tpl)) if n_tpl > 1 else 0.0
        max_ratio = (max(self.tid.values()) / n) if n else 0.0
        cost_rate = self.cost_sum / w
        avg_cost = self.cost_sum / n if n else 0.0
        tbl_H = _entropy(self.tbl, n)
        tbl_Hn = tbl_H / math.log(max(2, len(self.tbl))) if len(self.tbl) > 1 else 0.0
        burst = qps / max(0.05, self.rate_ema) if self.rate_ema > 0 else 1.0
        return {
            "qps": qps,
            "n_tpl": n_tpl,
            "entropy": H,
            "entropy_norm": Hn,
            "max_tpl_ratio": max_ratio,
            "cost_rate": cost_rate,
            "avg_cost": avg_cost,
            "max_cost": self.max_cost,
            "table_entropy_norm": tbl_Hn,
            "sensitive_ratio": self.n_sens / n if n else 0.0,
            "err_ratio": self.n_err / n if n else 0.0,
            "burst_ratio": burst,
            "trust": 0.7 * self.trust + 0.3 * self.stable_trust,
            "n_seen": len(self.seen),
            "age": max(0.0, now - self.last_ts),
            "short_qps": len(self.short_ev) /
                         max(1.0, config.CHURN_SHORT_WINDOW),
            "short_n_tpl": len(self.short_tid),
            "churn_rate": (len(self.short_tid) /
                           max(1.0, len(self.short_ev))),
            "stable_trust": self.stable_trust,
        }

    def signature(self, now):
        """Compact signature used to correlate short-lived identities."""
        f = self.features(now)
        return {
            "qps": f["qps"], "cost_rate": f["cost_rate"],
            "avg_cost": f["avg_cost"], "entropy": f["entropy_norm"],
            "max_tpl": f["max_tpl_ratio"], "sensitive": f["sensitive_ratio"],
            "burst": f["burst_ratio"],
            "short_n_tpl": f["short_n_tpl"],
            "churn": f["churn_rate"],
        }


class BehaviorTracker:
    def __init__(self):
        self.users = {}
        self.global_rate = 0.0
        self._rate_ts = time.time()
        self._rate_n = 0

    def get(self, uid) -> UserWindow:
        u = self.users.get(uid)
        if u is None:
            u = UserWindow(time.time())
            self.users[uid] = u
        return u

    def update(self, uid, ts, tid, cost, tables, sensitive, ok):
        u = self.get(uid)
        u.push(ts, tid, cost, tables, sensitive, ok)
        self._rate_n += 1

    def decay_trust(self, ts, interval=1.0):
        """Move every trust value slowly back to the neutral prior."""
        a = 0.02
        for u in self.users.values():
            u.trust += (0.5 - u.trust) * a
