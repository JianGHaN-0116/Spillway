"""SQL proxy: feature extraction -> risk assessment -> priority admission.

Protocol (newline delimited JSON over TCP):
    request   {"qid":int,"uid":str,"sql":str,"ts":float,"atk":0/1}
    response  {"qid":int,"status":...,"lat_ms":...,"queue":...,"risk":...,
               "cost":...,"anom":...,"beh":...,"sys":...,"t_arr":...}
"""
import argparse
import asyncio
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import config, db
from .behavior import BehaviorTracker
from .controller import AdaptiveController, TokenBucket
from .cost import CostModel
from .detection import RiskEngine, load_models
from .features import behavior_vector
from .parser import SemanticCache, template_id
from .scheduler import Scheduler, Item
from .system_state import SystemMonitor

# --------------------------------------------------------------------------
METHODS = {
    # raw passthrough: execute immediately, no features, no queues
    "passthrough": dict(mode="passthrough"),
    # B0 : no defence - FIFO, no rejection
    "none": dict(mode="none"),
    # B1 : static per-user QPS limit
    "qps": dict(mode="qps", qps_limit=60.0),
    # B2 : anomaly detection only (Isolation Forest)
    "anomaly": dict(mode="anomaly", threshold=0.50),
    # B2b : auto-encoder reconstruction error
    "autoencoder": dict(mode="anomaly", detector="autoencoder", threshold=0.50),
    # B3 : cost-aware admission + shortest-cost-first scheduling
    "cost": dict(mode="cost"),
    # Reviewer-strengthened cost baselines.  These deliberately expose only
    # the stated signal so that the comparison does not hide a behavioural
    # or trust feature inside a baseline.
    "cost_rate": dict(mode="cost_rate"),
    "cost_fair": dict(mode="cost_fair", cost_isolation=True),
    "cost_anomaly": dict(mode="cost_anomaly", threshold=0.50),
    # B4 : proposed
    "proposed": dict(mode="proposed", use_novelty=False),
    "proposed_full": dict(mode="proposed", use_group=True,
                           use_pressure=True, use_group_budget=True,
                           use_novelty=True),
    "proposed_group": dict(mode="proposed", use_group=True,
                            use_group_budget=True, use_novelty=False),
    "proposed_pressure": dict(mode="proposed", use_pressure=True,
                               use_novelty=False),
    "proposed_novelty": dict(mode="proposed", use_novelty=True),
    # Churn-tuned policy: pace novel/group traffic immediately, while
    # requiring repeated evidence before a group hard-rejection.
    "proposed_guarded": dict(mode="proposed", use_group=True,
                              use_pressure=True, use_group_budget=True,
                              use_novelty=True, guarded=True),
    # Mechanism attribution used by the revision matrix.
    "wo_allowance": dict(mode="proposed", use_allowance=False),
    "wo_cost_isolation": dict(mode="proposed", cost_isolation=False),
    "wo_trust_discount": dict(mode="proposed", trust_discount=0.0),
    "only_allowance": dict(mode="allowance"),
    # ---- ablations ----
    "wo_semantic": dict(mode="proposed", use_semantic=False),
    "wo_cost": dict(mode="proposed", use_cost=False),
    "wo_behavior": dict(mode="proposed", use_behavior=False),
    "wo_system": dict(mode="proposed", use_system=False),
    "wo_feedback": dict(mode="proposed", use_feedback=False),
    "wo_trust": dict(mode="proposed", use_trust=False),
    # Pre-fix ordering: trust is written only when a query is admitted, so an
    # identity whose traffic we reject most cleanly never learns it is being
    # rejected.  This is the ablation behind the first contribution's
    # "trust must be updated on rejected traffic" finding.
    "wo_trust_on_reject": dict(mode="proposed", trust_on_reject=False),
}


class Proxy:
    def __init__(self, method="proposed", port=None, concurrency=None,
                 model_path=None, log_dir=None, window=None, theta_low=None,
                 theta_high=None, quota_h=None, fast_share=None,
                 collect=False, qps_limit=None, anom_threshold=None,
                 explain_qps=None, group_confirm_windows=None,
                 novelty_cap=None):
        self.collect = collect
        self.samples = []
        self.cfg = dict(METHODS.get(method, METHODS["proposed"]))
        if method not in METHODS:
            # Silently falling back to `proposed` would make a typo in
            # --method produce a run that looks like the defence and quietly
            # invalidate an ablation.
            raise SystemExit("unknown method %r; known: %s"
                             % (method, ", ".join(sorted(METHODS))))
        if qps_limit is not None:
            self.cfg["qps_limit"] = float(qps_limit)
        if anom_threshold is not None:
            self.cfg["threshold"] = float(anom_threshold)
        self.method = method
        self.port = port or config.PROXY_PORT
        self.C = concurrency or config.DB_CONCURRENCY
        if window:
            config.WINDOW = float(window)
        if theta_low:
            config.THETA_LOW = float(theta_low)
        if theta_high:
            config.THETA_HIGH = float(theta_high)

        self.cost_model = CostModel(config.DSN, explain_qps=explain_qps)
        self.sem_cache = SemanticCache()
        self.behavior = BehaviorTracker()
        self.monitor = SystemMonitor(config.DSN_ADMIN)
        self.monitor.start()

        # cost_fair is a queueing baseline and therefore retains the proposed
        # scheduler's isolated capacity without using the risk engine.
        single = self.cfg["mode"] not in ("proposed", "cost_fair")
        self.scheduler = Scheduler(
            C=self.C,
            reserve_h=1.0 if single else (quota_h or config.RESERVE_H),
            reserve_m=0.0 if single else config.RESERVE_M,
            fast_share=fast_share if fast_share is not None else config.FAST_SHARE,
        )
        self.scheduler.cost_isolation = self.cfg.get("cost_isolation", True)
        self.scheduler.borrow_trusted_only = bool(self.cfg.get("guarded"))
        self.scheduler.borrow_high_priority = bool(self.cfg.get("guarded"))
        if self.cfg.get("guarded"):
            self.scheduler.depth_limit["H"] = config.GUARD_QUEUE_DEPTH_H
            self.scheduler.depth_limit["M"] = config.GUARD_QUEUE_DEPTH_M
        if single:
            self.scheduler.cost_isolation = False
            self.scheduler.depth_limit = {p: 200000 for p in ("H", "M", "L")}
            self.scheduler.cap_l_override = self.C

        self.controller = AdaptiveController(
            self.monitor, self.scheduler,
            enabled=self.cfg.get("use_feedback", True))

        self.detector, self.norm = None, None
        if self.cfg.get("detector") == "autoencoder":
            default_mp = os.path.join(config.MODEL_DIR, "calib_ae.pkl")
        else:
            default_mp = os.path.join(config.MODEL_DIR, "calib.pkl")
        mp = model_path or default_mp
        if os.path.exists(mp) and self.cfg["mode"] in (
                "anomaly", "cost_anomaly", "proposed"):
            self.detector, self.norm = load_models(mp)
        if self.norm is None:
            from .features import Normalizer
            self.norm = Normalizer()

        self.engine = RiskEngine(
            detector=self.detector, norm=self.norm,
            use_semantic=self.cfg.get("use_semantic", True),
            use_cost=self.cfg.get("use_cost", True),
            use_behavior=self.cfg.get("use_behavior", True),
            use_system=self.cfg.get("use_system", True),
            use_trust=self.cfg.get("use_trust", True),
            trust_discount=self.cfg.get("trust_discount"))

        self.executor = ThreadPoolExecutor(max_workers=self.C)
        self._local = threading.local()
        self.qps_buckets = {}
        self.cost_rate_buckets = {}
        self.id_buckets = {}
        self.novelty_buckets = {}
        self.n_novelty_reject = 0
        self.group_buckets = {}
        self.group_novelty_buckets = {}
        self.uid_group = {}
        self.group_sig = {}
        self.group_last = {}
        self.group_first = {}
        self.group_churn = {}
        self.group_accept = {}
        self.group_reject = {}
        self.n_group_reject = 0
        self.novelty_total = 0
        self.band_state = {}
        self.group_confirm_windows = max(
            1, int(group_confirm_windows if group_confirm_windows is not None
                   else config.GUARD_GROUP_CONFIRM_WINDOWS))
        self.novelty_cap = max(
            0.05, float(novelty_cap if novelty_cap is not None
                        else config.GUARD_NOVELTY_CAP))

        self.n_arrive = 0
        self.n_reject = 0
        self.n_exec = 0
        self.n_flag = 0
        self.recent_arrive = 0
        self.recent_flag = 0
        self.decide_ms = 0.0
        self.n_decide_err = 0
        self.n_dispatch_err = 0
        self._anom_cache = {}
        self._pending_vec = {}
        self.anom_ms = 0.0
        self.anom_n = 0
        self.ANOM_REFRESH = float(os.environ.get("DASFAA_ANOM_REFRESH", "0.5"))
        self.series = []
        self.log_dir = log_dir or config.LOG_DIR
        os.makedirs(self.log_dir, exist_ok=True)
        self.t_start = None
        self.records = []

    # ------------------------------------------------------------------
    def _conn(self):
        c = getattr(self._local, "conn", None)
        if c is None:
            c = db.connect()
            db.session_tune(c)
            self._local.conn = c
        return c

    def _run_sql(self, sql, item=None):
        conn = self._conn()
        cur = conn.cursor()
        if item is not None:
            item.t_thread = time.time()
        t0 = time.perf_counter()
        cur.execute(sql)
        n = cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0
        if cur.description:
            rows = cur.fetchall()
            n = len(rows)
        if item is not None:
            item.db_ms = (time.perf_counter() - t0) * 1000.0
        cur.close()
        return n

    # ------------------------------------------------------------------
    # ------------------------------------------------------------------
    def anomaly_cached(self, uid, bf, sem):
        """Behavioural anomaly of a user.

        Per-user behaviour evolves at window granularity, so scoring every
        single query would burn CPU without adding information.  Vectors are
        therefore refreshed in a batch every ANOM_REFRESH seconds; a user
        seen for the very first time is scored synchronously so that a
        freshly appearing attacker is assessed immediately.
        """
        a = self._anom_cache.get(uid)
        if a is None:
            a = self.engine.anomaly(bf, sem)
            self._anom_cache[uid] = a
        if self.detector is not None and self.engine.use_behavior:
            self._pending_vec[uid] = behavior_vector(bf, self.norm)
        return a

    async def anom_batch_loop(self):
        while True:
            await asyncio.sleep(self.ANOM_REFRESH)
            if not self._pending_vec:
                continue
            uids = list(self._pending_vec.keys())
            X = np.asarray([self._pending_vec[u] for u in uids], dtype=float)
            self._pending_vec.clear()
            t0 = time.perf_counter()
            try:
                sc = self.detector.score_batch(X)
            except Exception:
                continue
            self.anom_ms += (time.perf_counter() - t0) * 1000.0
            self.anom_n += len(uids)
            for u, s in zip(uids, sc):
                self._anom_cache[u] = float(s)

    # ------------------------------------------------------------------
    def allowance(self, trust):
        """Per-identity q/s a degraded identity may send into M/L."""
        t = min(1.0, max(0.0, trust))
        return config.IDQPS_MIN + (config.IDQPS_MAX - config.IDQPS_MIN) * t * t

    def allow(self, uid, trust):
        b = self.id_buckets.get(uid)
        rate = self.allowance(trust)
        if b is None:
            b = TokenBucket(rate, max(1.0, rate * 2.0))
            self.id_buckets[uid] = b
        else:
            b.set_rate(rate)
        return b.take()

    def novelty_take(self, uid):
        """Per-identity allowance for previously unseen query structures."""
        b = self.novelty_buckets.get(uid)
        rate = config.NOVELTY_QPS * (self.novelty_cap
                                      if self.cfg.get("guarded") else 1.0)
        if b is None:
            b = TokenBucket(rate, max(1.0, rate))
            self.novelty_buckets[uid] = b
        elif self.cfg.get("guarded"):
            b.set_rate(rate)
        return b.take()

    def _group_for(self, uid, ts):
        """Assign correlated short-lived identities to a shared cohort."""
        sig = self.behavior.get(uid).signature(ts)
        best, best_sim = None, 0.0
        def sim(a, b):
            # Use stable, bounded distances.  The old burst ratio is based on
            # a short inter-arrival interval and split one rotating cohort
            # into many groups even when its workload was identical.
            vals = []
            x, y = float(a.get("qps", 0.0)), float(b.get("qps", 0.0))
            # Relative separation is more informative below a few q/s: a
            # rotating 2 q/s identity should not join a normal 0.5 q/s user,
            # while two 8 q/s Sybil identities should still match.
            vals.append(1.0 - min(1.0, abs(x-y) /
                                   max(1.0, min(x, y) + 0.5)))
            x, y = float(a.get("cost_rate", 0.0)), float(b.get("cost_rate", 0.0))
            vals.append(1.0 - min(1.0, abs(x-y) / max(config.COST_REF, x, y)))
            x, y = float(a.get("avg_cost", 0.0)), float(b.get("avg_cost", 0.0))
            vals.append(1.0 - min(1.0, abs(x-y) / max(config.COST_REF, x, y)))
            for k in ("entropy", "max_tpl", "sensitive"):
                x, y = float(a.get(k, 0.0)), float(b.get(k, 0.0))
                vals.append(1.0 - min(1.0, abs(x-y)))
            return sum(vals) / len(vals)

        # A greedy online assignment can leave two nearly identical attack
        # cohorts in separate groups when their first requests arrive during
        # different short-window phases.  Merge only high-rate groups with a
        # very strong signature match; the qps guard keeps normal low-rate
        # identities from being folded into a Sybil group.
        gids = list(self.group_sig)
        for i, left in enumerate(gids):
            if left not in self.group_sig:
                continue
            for right in gids[i + 1:]:
                if right not in self.group_sig:
                    continue
                a, b = self.group_sig[left], self.group_sig[right]
                if min(float(a.get("qps", 0.0)),
                       float(b.get("qps", 0.0))) < 2.0:
                    continue
                if sim(a, b) < 0.88:
                    continue
                keep, drop = (left, right)
                if sum(1 for g in self.uid_group.values() if g == right) > \
                        sum(1 for g in self.uid_group.values() if g == left):
                    keep, drop = right, left
                for member, group in list(self.uid_group.items()):
                    if group == drop:
                        self.uid_group[member] = keep
                self.group_last[keep] = max(self.group_last.get(keep, ts),
                                            self.group_last.get(drop, ts))
                self.group_accept[keep] = self.group_accept.get(keep, 0) + \
                    self.group_accept.pop(drop, 0)
                self.group_reject[keep] = self.group_reject.get(keep, 0) + \
                    self.group_reject.pop(drop, 0)
                self.group_first[keep] = min(self.group_first.get(keep, ts),
                                             self.group_first.get(drop, ts))
                self.group_churn[keep] = self.group_churn.get(keep, 0) + \
                    self.group_churn.pop(drop, 0)
                self.group_sig.pop(drop, None)
                self.group_last.pop(drop, None)
                self.group_first.pop(drop, None)
                self.group_churn.pop(drop, None)
                break
        for gid, old in self.group_sig.items():
            if ts - self.group_last.get(gid, ts) <= config.GROUP_WINDOW:
                s = sim(sig, old)
                if s > best_sim:
                    best, best_sim = gid, s
        if best is None or best_sim < config.GROUP_SIM_THRESHOLD:
            best = "g%06d" % (len(self.group_sig) + 1)
            self.group_sig[best] = dict(sig)
            self.group_first[best] = ts
            self.group_churn[best] = 0
        else:
            old = self.group_sig[best]
            for k in old:
                old[k] = 0.8 * old[k] + 0.2 * sig[k]
        self.group_last[best] = ts
        self.uid_group[uid] = best
        return best

    def group_confirmed(self, gid, ts, members, pressure):
        """Require repeated churn evidence before a guarded hard rejection."""
        if not self.cfg.get("guarded"):
            return True
        windows = self.group_confirm_windows
        age = ts - self.group_first.get(gid, ts)
        return (members >= config.GUARD_GROUP_MIN_MEMBERS
                and age >= windows * config.GUARD_GROUP_CONFIRM_INTERVAL
                and self.group_churn.get(gid, 0) >=
                    windows * config.GUARD_GROUP_MIN_CHURN
                and pressure >= config.GUARD_GROUP_PRESSURE)

    def group_take(self, uid, ts, novelty=False):
        gid = self._group_for(uid, ts)
        members = sum(1 for g in self.uid_group.values() if g == gid)
        base = config.GROUP_NOVELTY_QPS if novelty else config.GROUP_QPS_BASE
        rate = base + config.GROUP_QPS_SQRT * max(1.0, members) ** 0.5
        buckets = self.group_novelty_buckets if novelty else self.group_buckets
        b = buckets.get(gid)
        if b is None:
            # A group is already an aggregate of identities.  Giving it a
            # two-second burst defeats the purpose of the shared budget.
            b = TokenBucket(rate, max(1.0, rate))
            buckets[gid] = b
        else:
            b.set_rate(rate)
        ok = b.take()
        stats = self.group_reject if not ok else self.group_accept
        stats[gid] = stats.get(gid, 0) + 1
        if not ok:
            self.n_group_reject += 1
        return ok, gid, members, rate

    def pressure(self, st):
        return max(0.0, min(1.0, 0.35 * st.get("cpu", 0.0)
                    + 0.30 * st.get("px_util", 0.0)
                    + 0.20 * min(1.0, st.get("active_conn", 0) / 48.0)
                    + 0.15 * min(1.0, (self.scheduler.depth("M")
                                        + self.scheduler.depth("L")) / 1000.0)))

    def decide(self, req, ts):
        t0 = time.perf_counter()
        sql = req["sql"]
        mode = self.cfg["mode"]
        if mode == "passthrough":
            return ("H", "admit", 0.0, 0.0, {"tables": [], "sensitive": 0},
                    {}, "pt")
        uid = req.get("uid", "anon")
        tid, sem = self.sem_cache.analyze(sql)
        # Novelty allowance: an identity may present only a bounded rate of
        # *new structures*.  Checked before the planner is consulted, so a
        # template-churn flood cannot buy EXPLAINs at line rate.
        novelty_limited = False
        novelty_group_limited = False
        if mode == "proposed" and self.cfg.get("use_novelty", False) \
                and tid not in self.cost_model.cache:
            self.novelty_total += 1
            if not self.novelty_take(uid):
                self.n_novelty_reject += 1
                if self.cfg.get("guarded"):
                    novelty_limited = True
                else:
                    return ("M", "reject", 0.0, 0.0, sem,
                            {"risk": 1.0}, tid)
            if self.cfg.get("use_group_budget"):
                ok, gid, members, rate = self.group_take(uid, ts, novelty=True)
            else:
                ok, gid, members, rate = True, None, 0, 0.0
            if not ok:
                self.n_novelty_reject += 1
                if self.cfg.get("guarded"):
                    novelty_group_limited = True
                else:
                    return ("M", "reject", 0.0, 0.0, sem,
                            {"risk": 1.0, "group_reject": 1.0,
                             "group": gid, "group_members": members,
                             "group_rate": rate}, tid)
            if self.cfg.get("guarded") and gid is not None:
                self.group_churn[gid] = self.group_churn.get(gid, 0) + 1
        acc = self.cost_model.get(sql, tid)
        cost_raw = acc["cost_raw"]
        cost_score = self.norm.cost_score(cost_raw)

        u = self.behavior.get(uid)
        bf = u.features(ts)
        if (self.cfg.get("guarded") and bf.get("qps", 0.0) >= 2.0
                and bf.get("short_n_tpl", 0) > 1):
            return ("L", "reject", cost_raw, cost_score, sem,
                    {"risk": 1.0, "fast_churn_reject": 1.0}, tid)
        trusted_candidate = bool(
            self.cfg.get("guarded") and
            getattr(u, "stable_trust", 0.5) >= 0.20 and
            bf.get("qps", 0.0) <= 2.0)
        st = self.monitor.snapshot()
        st["px_util"] = self.scheduler.util()

        mode = self.cfg["mode"]
        prio, decision, comps = "M", "admit", {}

        if mode == "none":
            prio = "H"

        elif mode == "qps":
            b = self.qps_buckets.get(uid)
            if b is None:
                b = TokenBucket(self.cfg["qps_limit"],
                                max(1.0, self.cfg["qps_limit"]))
                self.qps_buckets[uid] = b
            prio = "H"
            if not b.take():
                decision = "reject"

        elif mode == "anomaly":
            if self.detector is None:
                prio = "H"
            else:
                a = self.anomaly_cached(uid, bf, sem)
                comps = {"anomaly": a}
                prio = "H"
                if a >= self.cfg["threshold"]:
                    decision = "reject"

        elif mode == "cost":
            load = max(st.get("cpu", 0.0), st.get("px_util", 0.0))
            prio = "L" if cost_score >= config.COST_SPLIT else "H"
            if load > 0.6 and cost_score > (1.0 - load):
                decision = "reject"
            comps = {"cost": cost_score, "load": load}

        elif mode == "cost_rate":
            # Cost-rate baseline: one identity receives a token budget in
            # planner-cost units, independent of behaviour or trust.
            b = self.cost_rate_buckets.get(uid)
            rate = max(1.0, float(self.norm.ref.get("cost_rate_ref", 20.0)))
            if b is None:
                b = TokenBucket(rate, max(1.0, 2.0 * rate))
                self.cost_rate_buckets[uid] = b
            else:
                b.set_rate(rate)
            prio = "H"
            if not b.take(max(1.0, cost_raw)):
                decision = "reject"
            comps = {"cost_rate": cost_raw, "cost": cost_score}

        elif mode == "cost_fair":
            # Cost-aware fair queue: classify work by cost and use the
            # isolated scheduler, with no anomaly, behaviour, or trust gate.
            prio = "L" if cost_score >= config.COST_SPLIT else "H"
            comps = {"cost": cost_score}

        elif mode == "cost_anomaly":
            b = self.cost_rate_buckets.get(uid)
            rate = max(1.0, float(self.norm.ref.get("cost_rate_ref", 20.0)))
            if b is None:
                b = TokenBucket(rate, max(1.0, 2.0 * rate))
                self.cost_rate_buckets[uid] = b
            else:
                b.set_rate(rate)
            prio = "H"
            if not b.take(max(1.0, cost_raw)):
                decision = "reject"
            if self.detector is not None:
                a = self.anomaly_cached(uid, bf, sem)
                comps["anomaly"] = a
                if a >= self.cfg["threshold"]:
                    decision = "reject"
            comps.update({"cost_rate": cost_raw, "cost": cost_score})

        elif mode == "allowance":
            # Isolate the dynamic per-identity allowance as a standalone
            # baseline, without risk, feedback, or group evidence.
            prio = "M"
            if not self.allow(uid, getattr(u, "trust", 0.5)):
                decision = "reject"
            comps = {"trust": getattr(u, "trust", 0.5)}

        else:  # proposed
            comps = self.engine.evaluate(sem, cost_raw, bf, st,
                                         anomaly=self.anomaly_cached(uid, bf, sem))
            r = comps["risk"]
            p = self.pressure(st)
            comps["pressure"] = p
            low = config.THETA_LOW
            high = config.THETA_HIGH
            if self.cfg.get("use_pressure"):
                low = max(0.05, low - config.PRESSURE_ALPHA * p)
                high = max(low + 0.05, high - config.PRESSURE_BETA * p)
            if self.cfg.get("guarded"):
                prior = self.band_state.get(uid, "M")
                if prior == "H":
                    high += config.GUARD_HYSTERESIS
                elif prior == "L":
                    low = max(0.0, low - config.GUARD_HYSTERESIS)
            group_candidate = self.cfg.get("use_group", False)
            if self.cfg.get("guarded"):
                group_candidate = group_candidate and not trusted_candidate and (
                    bf.get("short_n_tpl", 0) > 1 or
                    bf.get("churn_rate", 0.0) >= 0.50)
            if group_candidate:
                group_ok, gid, members, rate = self.group_take(uid, ts)
                comps["group"] = gid
                comps["group_members"] = members
                comps["group_rate"] = rate
            else:
                group_ok, gid, members, rate = True, None, 0, 0.0
            group_limited = False
            if group_candidate and not group_ok:
                confirmed = self.group_confirmed(gid, ts, members, p)
                comps["group_confirmed"] = 1.0 if confirmed else 0.0
                if confirmed:
                    decision = "reject"
                    comps["group_reject"] = 1.0
                else:
                    group_limited = True
            if novelty_limited or novelty_group_limited:
                comps["novelty_limited"] = 1.0
            if novelty_group_limited:
                comps["novelty_group_limited"] = 1.0
            if trusted_candidate:
                comps["trusted_fast"] = 1.0
            tu = getattr(u, "trust", 0.5)
            if decision == "reject":
                prio = "L"
            elif r < low:
                prio = "H"
            elif r < high:
                prio = "M"
                # Every identity is held to its allowance in the M/L bands,
                # not only a degraded one: a brand-new identity starts at
                # neutral trust, so gating on trust alone left a cold-start
                # hole through which a fresh flood could inject ~1.4k q/s
                # while its behavioural window was still empty.
                if self.cfg.get("use_allowance", True) and not self.allow(uid, tu):
                    decision = "reject"
            else:
                prio = "L"
                self.recent_flag += 1
                # Degraded identities additionally face the global
                # load-and-pressure controller; a trusted identity that lands
                # in L is never rejected for its risk alone -- it is still
                # scheduled at the lowest priority and cannot borrow capacity.
                if self.cfg.get("use_allowance", True) and not self.allow(uid, tu):
                    decision = "reject"
                elif self.cfg.get("use_feedback", True) and \
                        tu < config.TRUST_GATE and not self.controller.admit_low():
                    decision = "reject"
            if self.cfg.get("guarded") and decision != "reject" \
                    and (novelty_limited or novelty_group_limited or group_limited):
                high_rate_churn = (bf.get("qps", 0.0) >= 5.0 and
                                   bf.get("short_n_tpl", 0) > 1)
                if p >= config.GUARD_GROUP_PRESSURE and \
                        (novelty_limited or novelty_group_limited or high_rate_churn):
                    decision, prio = "reject", "L"
                else:
                    prio = "L"
            if self.cfg.get("guarded") and decision != "reject":
                self.band_state[uid] = prio
            # Trust follows the identity's observed behaviour, so it is
            # updated on every arrival -- including the ones we reject.
            # Updating it only on execution (as before) meant that an
            # identity whose traffic was correctly rejected kept a moderate
            # trust for ever, which is exactly why the E7 flood stayed above
            # the gate and kept being admitted.  The update runs after the
            # routing decision but reads nothing the decision wrote, so the
            # default path is bit-for-bit the behaviour it had when the update
            # sat above it; `trust_on_reject=False` restores the pre-fix
            # ordering for the ablation.
            if self.engine.use_trust and (decision != "reject"
                                          or self.cfg.get("trust_on_reject", True)):
                u.trust = RiskEngine.trust_update(
                    u.trust, float(comps.get("behavior_raw", 0.0)))
                if self.cfg.get("guarded"):
                    u.stable_trust = (0.98 * getattr(u, "stable_trust", 0.5)
                                      + 0.02 * u.trust)
            comps["risk"] = r
            comps["trust"] = tu

        self.decide_ms += (time.perf_counter() - t0) * 1000.0
        return prio, decision, cost_raw, cost_score, sem, comps, tid

    # ------------------------------------------------------------------
    def make_writer(self, writer, qid):
        def _w(item):
            try:
                lat = (item.t_end - item.t_arr) * 1000.0
                writer.write((json.dumps({
                    "qid": qid, "status": item.status, "lat_ms": round(lat, 3),
                    "queue": item.queue, "cls": item.cls,
                    "risk": round(item.risk or 0.0, 4),
                    "cost": round(item.cost_score or 0.0, 4),
                    "n": item.rows, "t_arr": item.t_arr,
                    "t_disp": item.t_start, "t_end": item.t_end,
                    "t_thread": item.t_thread, "db_ms": item.db_ms,
                    "trust": round(float(item.comps.get("trust", -1.0)), 4)
                    if item.comps else -1.0,
                    "braw": round(float(item.comps.get("behavior_raw", -1.0)), 4)
                    if item.comps else -1.0,
                    "anom": round(float(item.comps.get("anomaly_raw", -1.0)), 4)
                    if item.comps else -1.0,
                    "beh": round(float(item.comps.get("behavior", -1.0)), 4)
                    if item.comps else -1.0,
                    "sys": round(float(item.comps.get("system", -1.0)), 4)
                    if item.comps else -1.0,
                    "pressure": round(float(item.comps.get("pressure", -1.0)), 4)
                    if item.comps else -1.0,
                    "group": item.comps.get("group", "") if item.comps else "",
                    "group_members": item.comps.get("group_members", 0)
                    if item.comps else 0,
                    "group_rate": item.comps.get("group_rate", 0.0)
                    if item.comps else 0.0,
                    "rej": item.rej_path or "", "ptry": item.prio_try or "",
                }) + "\n").encode())
            except Exception:
                pass
        return _w

    async def handle(self, reader, writer):
        loop = asyncio.get_event_loop()
        while True:
            try:
                line = await reader.readline()
            except Exception:
                break
            if not line:
                break
            try:
                req = json.loads(line)
            except Exception:
                continue
            ts = time.time()
            self.n_arrive += 1
            self.recent_arrive += 1
            try:
                (prio, decision, cost_raw, cost_score, sem, comps,
                 tid) = self.decide(req, ts)
            except Exception as exc:
                # a feature/extractor failure must never take the proxy down:
                # fall back to a permissive decision
                self.n_decide_err += 1
                if self.n_decide_err < 5:
                    import traceback
                    traceback.print_exc()
                prio, decision = "M", "admit"
                cost_raw, cost_score, comps = 0.0, 0.0, {}
                sem = {"tables": [], "sensitive": 0}
                tid = "err"

            item = Item(qid=req["qid"], sql=req["sql"], uid=req.get("uid"),
                        sem=sem, cost_raw=cost_raw, cost_score=cost_score,
                        risk=comps.get("risk", 0.0), comps=comps, t_arr=ts,
                        is_attack=req.get("atk", 0), template=tid,
                        writer=self.make_writer(writer, req["qid"]))

            if decision == "reject":
                item.status = "rejected"
                item.t_end = time.time()
                item.rej_path = "admission_" + prio
                # A rejected query is still a real behavioural observation.
                # Not recording it starves the sliding window: the window
                # drains, the resulting degenerate vector keeps the identity
                # rejected, and the rejection becomes self-sustaining.
                self.behavior.update(item.uid, item.t_end, item.template,
                                     item.cost_raw, item.sem.get("tables", []),
                                     item.sem.get("sensitive", 0), 1)
                self.n_reject += 1
                item.writer(item)
                continue

            if self.cfg["mode"] == "passthrough":
                item.queue, item.cls = "H", "fast"
                self.n_exec += 1
                asyncio.get_event_loop().create_task(
                    self.execute_passthrough(item))
                continue

            res = self.scheduler.enqueue_sync(item, prio)
            if res == "reject":
                item.status = "rejected"
                item.t_end = time.time()
                # A rejected query is still a real behavioural observation.
                # Not recording it starves the sliding window: the window
                # drains, the resulting degenerate vector keeps the identity
                # rejected, and the rejection becomes self-sustaining.
                self.behavior.update(item.uid, item.t_end, item.template,
                                     item.cost_raw, item.sem.get("tables", []),
                                     item.sem.get("sensitive", 0), 1)
                self.n_reject += 1
                item.writer(item)
                continue
            await self.scheduler.notify()

    # ------------------------------------------------------------------
    async def dispatch_loop(self):
        while True:
            try:
                item = await self.scheduler.pop_eligible()
                asyncio.get_event_loop().create_task(self.execute(item))
            except asyncio.CancelledError:
                raise
            except Exception:
                self.n_dispatch_err += 1
                if self.n_dispatch_err < 3:
                    import traceback
                    traceback.print_exc()
                await asyncio.sleep(0.01)

    async def execute(self, item):
        loop = asyncio.get_event_loop()
        item.t_start = time.time()
        item.t_submit = item.t_start
        try:
            item.rows = await loop.run_in_executor(self.executor,
                                                   self._run_sql, item.sql, item)
            item.status = "ok"
        except Exception:
            item.status = "error"
        item.t_end = time.time()
        self.n_exec += 1
        self.scheduler.complete(item)
        await self.scheduler.notify()
        # behavioural bookkeeping (result of the query, not its arrival)
        self.behavior.update(item.uid, item.t_end, item.template,
                             item.cost_raw, item.sem.get("tables", []),
                             item.sem.get("sensitive", 0),
                             1 if item.status == "ok" else 0)
        try:
            item.writer(item)
        except Exception:
            pass

    # ------------------------------------------------------------------
    async def collect_loop(self):
        from .features import behavior_vector
        while True:
            await asyncio.sleep(1.0)
            now = time.time()
            users = self.behavior.users
            if len(users) > 4000:
                users = dict(list(users.items())[:4000])
            for uid, u in users.items():
                bf = u.features(now)
                if bf["qps"] <= 0:
                    continue
                self.samples.append({
                    "uid": uid, "ts": now,
                    "vec": behavior_vector(bf, self.norm),
                    "qps": bf["qps"], "cost_rate": bf["cost_rate"],
                    "entropy_norm": bf["entropy_norm"],
                    "max_tpl_ratio": bf["max_tpl_ratio"],
                    "n_tpl": bf["n_tpl"],
                })

    async def execute_passthrough(self, item):
        loop = asyncio.get_event_loop()
        item.t_start = time.time()
        try:
            item.rows = await loop.run_in_executor(self.executor,
                                                   self._run_sql, item.sql)
            item.status = "ok"
        except Exception:
            item.status = "error"
        item.t_end = time.time()
        try:
            item.writer(item)
        except Exception:
            pass

    async def control_loop(self):
        while True:
            await asyncio.sleep(0.5)
            now = time.time()
            self.controller.tick(now)
            arr = self.recent_arrive
            flag = self.recent_flag
            self.recent_arrive = 0
            self.recent_flag = 0
            self.monitor.set_proxy(
                q_h=self.scheduler.depth("H"), q_m=self.scheduler.depth("M"),
                q_l=self.scheduler.depth("L"),
                arrival=arr / 0.5, flagged=(flag / arr) if arr else 0.0,
                inflight=self.scheduler.total_inflight,
                util=self.scheduler.util())
            st = self.monitor.snapshot()
            self.series.append({
                "t": now - (self.t_start or now), "cpu": st.get("cpu", 0.0),
                "mem": st.get("mem", 0.0),
                "active_conn": st.get("active_conn", 0),
                "tps": st.get("tps", 0.0),
                "cache_hit": st.get("cache_hit", 1.0),
                "q_h": self.scheduler.depth("H"),
                "q_m": self.scheduler.depth("M"),
                "q_l": self.scheduler.depth("L"),
                "inflight": self.scheduler.total_inflight,
                "inflight_H": self.scheduler.inflights()["H"],
                "inflight_M": self.scheduler.inflights()["M"],
                "inflight_L": self.scheduler.inflights()["L"],
                "rate_l": self.controller.rate,
                "load": self.controller.load,
            })

    # ------------------------------------------------------------------
    async def run(self, duration=None):
        self.t_start = time.time()
        server = await asyncio.start_server(self.handle, config.PROXY_HOST,
                                            self.port, backlog=2048)
        print("[proxy] method=%s port=%d C=%d ready" % (self.method, self.port,
                                                        self.C), flush=True)
        d = asyncio.ensure_future(self.dispatch_loop())
        c = asyncio.ensure_future(self.control_loop())
        cl = asyncio.ensure_future(self.collect_loop()) if self.collect else None
        ab = asyncio.ensure_future(self.anom_batch_loop())
        if duration:
            await asyncio.sleep(duration)
            d.cancel()
            c.cancel()
            ab.cancel()
            if cl:
                cl.cancel()
            server.close()
            self.dump()
        else:
            async with server:
                await server.serve_forever()

    def dump(self):
        tag = os.environ.get("DASFAA_RUN_NAME")
        out = os.path.join(self.log_dir, "proxy_%s.json"
                           % (tag if tag else "%s_%d" % (self.method,
                                                         int(self.t_start))))
        with open(out, "w") as f:
            json.dump({
                "method": self.method, "C": self.C,
                "n_arrive": self.n_arrive, "n_reject": self.n_reject,
                "n_exec": self.n_exec,
                "decide_ms": self.decide_ms,
                "anom_ms": self.anom_ms, "anom_n": self.anom_n,
                "n_parse": self.sem_cache.n_parse,
                "n_decide_err": self.n_decide_err,
                "n_explain": self.cost_model.n_explain,
                "n_plan_skip": self.cost_model.n_skip,
                "n_novelty_reject": self.n_novelty_reject,
                "n_novelty_total": self.novelty_total,
                "n_group_reject": self.n_group_reject,
                "n_groups": len(self.group_sig),
                "group_stats": {
                    gid: {"members": sum(1 for g in self.uid_group.values()
                                          if g == gid),
                          "accepted": self.group_accept.get(gid, 0),
                          "rejected": self.group_reject.get(gid, 0),
                          "signature": sig}
                    for gid, sig in self.group_sig.items()
                },
                "explain_ms": self.cost_model.explain_ms,
                "n_admit": self.scheduler.n_admit,
                "n_timeout": self.scheduler.n_timeout,
                "n_dispatch": self.scheduler.n_dispatch,
                "n_dispatch_err": self.n_dispatch_err,
                "n_rej_depth": self.scheduler.n_rej_depth,
                "series": self.series,
            }, f)
        print("[proxy] wrote %s" % out, flush=True)
        if self.collect:
            tag = os.environ.get("DASFAA_RUN_NAME")
            sp = os.path.join(self.log_dir, "behavior_samples%s.json"
                              % (("_" + tag) if tag else ""))
            with open(sp, "w") as f:
                json.dump(self.samples, f)
            print("[proxy] wrote %d behaviour samples -> %s"
                  % (len(self.samples), sp), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--method", default="proposed")
    ap.add_argument("--port", type=int, default=config.PROXY_PORT)
    ap.add_argument("--concurrency", type=int, default=config.DB_CONCURRENCY)
    ap.add_argument("--duration", type=float, default=0)
    ap.add_argument("--model", default=None)
    ap.add_argument("--window", type=float, default=None)
    ap.add_argument("--theta-low", type=float, default=None)
    ap.add_argument("--theta-high", type=float, default=None)
    ap.add_argument("--quota-h", type=float, default=None)
    ap.add_argument("--fast-share", type=float, default=None)
    ap.add_argument("--log-dir", default=None)
    ap.add_argument("--collect", action="store_true")
    # Threshold overrides, used to sweep the baselines over their own operating
    # point so that a comparison is against their frontier rather than against
    # one arbitrary setting.
    ap.add_argument("--qps-limit", type=float, default=None)
    ap.add_argument("--anom-threshold", type=float, default=None)
    # Planner-call budget.  The default is the bounded policy; passing a huge
    # value reproduces the unbounded behaviour, which is how the template-churn
    # experiment is run with and without the bound.
    ap.add_argument("--explain-qps", type=float, default=None)
    ap.add_argument("--group-confirm-windows", type=int, default=None)
    ap.add_argument("--novelty-cap", type=float, default=None)
    a = ap.parse_args()

    p = Proxy(method=a.method, port=a.port, concurrency=a.concurrency,
              model_path=a.model, log_dir=a.log_dir, window=a.window,
              theta_low=a.theta_low, theta_high=a.theta_high,
              quota_h=a.quota_h, fast_share=a.fast_share,
              collect=a.collect, qps_limit=a.qps_limit,
              anom_threshold=a.anom_threshold, explain_qps=a.explain_qps,
              group_confirm_windows=a.group_confirm_windows,
              novelty_cap=a.novelty_cap)
    asyncio.run(p.run(a.duration if a.duration > 0 else None))


if __name__ == "__main__":
    main()
