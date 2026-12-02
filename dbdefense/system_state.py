"""Real-time DBMS / host state monitoring  (F_r)."""
import os
import threading
import time

from . import db


def _cpu_snapshot():
    with open("/proc/stat") as f:
        for line in f:
            if line.startswith("cpu "):
                v = [float(x) for x in line.split()[1:]]
                idle = v[3] + v[4]
                total = sum(v[:8])
                return total, idle
    return 0.0, 1.0


def _mem_usage():
    info = {}
    with open("/proc/meminfo") as f:
        for line in f:
            k, v = line.split(":", 1)
            info[k] = float(v.split()[0])
    total = info.get("MemTotal", 1.0)
    avail = info.get("MemAvailable", total)
    return 1.0 - avail / total


class SystemMonitor(threading.Thread):
    """Samples host + DBMS state every `interval` seconds."""

    def __init__(self, dsn, interval=0.5):
        super().__init__(daemon=True)
        self.interval = interval
        self.conn = db.connect(admin=True)
        self.lock = threading.Lock()
        self.stop_flag = False
        self.state = {
            "cpu": 0.0, "mem": 0.0, "active_conn": 0, "total_conn": 0,
            "tps": 0.0, "cache_hit": 1.0, "db_queue": 0,
            "load": 0.0,
        }
        # proxy-supplied state
        self.proxy = {"q_h": 0, "q_m": 0, "q_l": 0, "arrival": 0.0,
                      "flagged": 0.0, "p95_ms": 0.0, "inflight": 0,
                      "util": 0.0}
        self._prev = _cpu_snapshot()
        self._prev_xact = None
        self._prev_blk = None
        self._prev_t = time.time()

    # ------------------------------------------------------------------
    def _sample_db(self):
        try:
            return db.status_totals(self.conn)
        except Exception:
            try:
                self.conn.rollback()
            except Exception:
                pass
            return None

    def run(self):
        while not self.stop_flag:
            time.sleep(self.interval)
            now = time.time()
            dt = max(1e-3, now - self._prev_t)
            tot, idle = _cpu_snapshot()
            d_tot, d_idle = tot - self._prev[0], idle - self._prev[1]
            cpu = 1.0 - (d_idle / d_tot) if d_tot > 0 else 0.0
            self._prev = (tot, idle)
            db = self._sample_db()
            st = {}
            st["cpu"] = max(0.0, min(1.0, cpu))
            st["mem"] = _mem_usage()
            if db:
                a, t, x, h, r = db
                st["active_conn"] = a
                st["total_conn"] = t
                if self._prev_xact is not None:
                    st["tps"] = max(0.0, (x - self._prev_xact) / dt)
                    bh = (h - self._prev_blk[0]) if self._prev_blk else 0
                    br = (r - self._prev_blk[1]) if self._prev_blk else 0
                    st["cache_hit"] = (bh / (bh + br)) if (bh + br) > 0 else 1.0
                else:
                    st["tps"], st["cache_hit"] = 0.0, 1.0
                self._prev_xact = x
                self._prev_blk = (h, r)
            with self.lock:
                self.state.update(st)
                self.state["load"] = max(st.get("cpu", 0.0),
                                         min(1.0, st.get("active_conn", 0) / 64.0))
            self._prev_t = now

    # ------------------------------------------------------------------
    def set_proxy(self, **kw):
        with self.lock:
            self.proxy.update(kw)

    def snapshot(self):
        with self.lock:
            s = dict(self.state)
            s.update({("px_" + k): v for k, v in self.proxy.items()})
        return s

    def stop(self):
        self.stop_flag = True
