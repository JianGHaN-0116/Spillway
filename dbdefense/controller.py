"""Adaptive feedback controller: system state -> admission rate / capacity."""
import time

from . import config


class TokenBucket:
    def __init__(self, rate, capacity=None):
        self.rate = rate
        self.capacity = capacity if capacity is not None else max(1.0, rate)
        self.tokens = self.capacity
        self.last = time.time()

    def take(self, n=1.0):
        now = time.time()
        self.tokens = min(self.capacity,
                          self.tokens + (now - self.last) * self.rate)
        self.last = now
        if self.tokens >= n:
            self.tokens -= n
            return True
        return False

    def set_rate(self, rate):
        self.rate = max(0.0, rate)
        self.capacity = max(1.0, self.rate)


class AdaptiveController:
    """Rate_t = Rate_max * (1 - L_t) * (1 - R_t)   (plan section 17)."""

    def __init__(self, monitor, scheduler, enabled=True):
        self.monitor = monitor
        self.scheduler = scheduler
        self.enabled = enabled
        self.bucket = TokenBucket(config.RATE_MAX)
        self.rate = config.RATE_MAX
        self.load = 0.0
        self.attack_risk = 0.0
        self.last_tick = time.time()
        self.history = []

    # ------------------------------------------------------------------
    def tick(self, now=None):
        now = now or time.time()
        dt = now - self.last_tick
        if dt < config.CONTROL_INTERVAL:
            return
        self.last_tick = now
        st = self.monitor.snapshot()
        cpu = st.get("cpu", 0.0)
        util = st.get("px_util", 0.0)
        conn = min(1.0, st.get("active_conn", 0) / 48.0)
        self.load = max(cpu, util, conn)
        self.attack_risk = st.get("px_flagged", 0.0)

        if not self.enabled:
            self.rate = 0.5 * config.RATE_MAX
        else:
            self.rate = config.RATE_MAX * (1 - self.load) * (1 - 0.8 * self.attack_risk)
            self.rate = max(config.RATE_MIN, min(config.RATE_MAX, self.rate))
        self.bucket.set_rate(self.rate)

        C = self.scheduler.C
        if self.enabled:
            cap_l = int(round((1 - self.load) * 0.20 * C * (1 - 0.8 * self.attack_risk)))
            self.scheduler.cap_l_override = max(1, min(C // 4, cap_l))
        else:
            self.scheduler.cap_l_override = config.CAP_L_MIN

        self.history.append((now, self.load, self.attack_risk, self.rate,
                             self.scheduler.cap_l_override))

    def admit_low(self):
        if not self.enabled:
            # static token bucket at a fixed rate: the "no feedback" ablation
            return self.bucket.take()
        return self.bucket.take()
