"""Anomaly detectors and the proposed risk-fusion engine."""
import math
import os
import pickle

import numpy as np
from sklearn.decomposition import PCA
from sklearn.ensemble import IsolationForest

from . import config
from .features import BEHAVIOR_DIMS, Normalizer, behavior_vector, _clip01


def _clip01f(x):
    return float(_clip01(x))


class ScoreMap:
    """Maps a raw detector score to a calibrated [0,1] anomaly degree.

    The map is piecewise linear in the quantiles of the *legitimate*
    calibration traffic:
        p50  -> 0.0      (typical behaviour)
        p95  -> 0.5      (only 5% of legitimate traffic is above this)
        p99.9 -> 1.0
    so a threshold of 0.5 costs ~5% false positives on legitimate traffic
    and the score keeps a probabilistic meaning.
    """

    def __init__(self):
        self.q = [0.0, 1.0, 2.0, 3.0]     # p50, p95, p99.9 anchors

    def fit(self, vals):
        vals = np.asarray(vals, dtype=float)
        vals = vals[np.isfinite(vals)]
        if vals.size == 0:
            self.q = [0.0, 1.0, 2.0, 3.0]
            return
        p50, p95, p999 = np.percentile(vals, [50, 95, 99.9])
        self.q = [float(p50), float(max(p95, p50 + 1e-9)),
                  float(max(p999, p95 + 1e-9)), float(max(vals.max(), p999 + 1e-9))]

    def __call__(self, x):
        p50, p95, p999, pmax = self.q
        if x <= p50:
            return 0.0
        if x <= p95:
            return 0.5 * (x - p50) / (p95 - p50)
        if x <= p999:
            return 0.5 + 0.5 * (x - p95) / (p999 - p95)
        return 1.0

    def state(self):
        return dict(zip(("p50", "p95", "p99.9", "max"), self.q))


class IsolationForestDetector:
    name = "iforest"

    def __init__(self, contamination=0.02, n_estimators=100, seed=7):
        # n_jobs must stay 1: for single-row scoring the joblib dispatch
        # overhead is an order of magnitude larger than the model itself.
        self.model = IsolationForest(n_estimators=n_estimators,
                                     contamination=contamination,
                                     random_state=seed, n_jobs=1)
        self.map = ScoreMap()
        self.fitted = False

    def fit(self, X):
        X = np.asarray(X, dtype=float)
        self.model.fit(X)
        raw = -self.model.score_samples(X)
        self.map.fit(raw)
        self.fitted = True

    def score_batch(self, X):
        """Score many behaviour vectors at once (the hot path)."""
        X = np.asarray(X, dtype=float)
        if not self.fitted or X.size == 0:
            return np.zeros(len(X))
        raw = -self.model.score_samples(X)
        return np.array([self.map(v) for v in raw])

    def score(self, x):
        if not self.fitted:
            return 0.0
        return float(self.score_batch(np.asarray([x], dtype=float))[0])


class AutoEncoderDetector:
    """Linear auto-encoder (PCA) reconstruction-error detector."""

    name = "autoencoder"

    def __init__(self, n_components=4, seed=7):
        self.pca = PCA(n_components=n_components, random_state=seed)
        self.map = ScoreMap()
        self.fitted = False
        self.mean = None
        self.scale = None

    def fit(self, X):
        X = np.asarray(X, dtype=float)
        self.mean = X.mean(axis=0)
        scale = X.std(axis=0)
        scale[scale < 1e-9] = 1.0
        self.scale = scale
        Z = (X - self.mean) / self.scale
        self.pca.fit(Z)
        rec = self.pca.inverse_transform(self.pca.transform(Z))
        raw = np.sqrt(((Z - rec) ** 2).sum(axis=1))
        self.map.fit(raw)
        self.fitted = True

    def score_batch(self, X):
        X = np.asarray(X, dtype=float)
        if not self.fitted or X.size == 0:
            return np.zeros(len(X))
        Z = (X - self.mean) / self.scale
        rec = self.pca.inverse_transform(self.pca.transform(Z))
        raw = np.sqrt(((Z - rec) ** 2).sum(axis=1))
        return np.array([self.map(v) for v in raw])

    def score(self, x):
        if not self.fitted:
            return 0.0
        return float(self.score_batch(np.asarray([x], dtype=float))[0])


class RuleDetector:
    """Plain per-user QPS threshold."""

    name = "rule"

    def __init__(self, qps_threshold=60.0):
        self.qps_threshold = qps_threshold
        self.fitted = True

    def fit(self, X):
        pass

    def score(self, x):
        qps = math.expm1(max(0.0, x[BEHAVIOR_DIMS.index("log_qps")]))
        return 1.0 if qps > self.qps_threshold else 0.0

    def score_batch(self, X):
        X = np.asarray(X, dtype=float)
        if X.size == 0:
            return np.zeros(0)
        qps = np.expm1(np.clip(X[:, BEHAVIOR_DIMS.index("log_qps")], 0, None))
        return (qps > self.qps_threshold).astype(float)


# --------------------------------------------------------------------------
class RiskEngine:
    """Fuses anomaly, behavioural and system-pressure evidence into R_q."""

    def __init__(self, detector=None, norm=None,
                 use_semantic=True, use_cost=True, use_behavior=True,
                 use_system=True, use_trust=True, trust_discount=None):
        self.detector = detector
        self.norm = norm or Normalizer()
        self.use_semantic = use_semantic
        self.use_cost = use_cost
        self.use_behavior = use_behavior
        self.use_system = use_system
        self.use_trust = use_trust
        self.trust_discount = trust_discount

    # ------------------------------------------------------------------
    def anomaly(self, bf, sem):
        if self.detector is None or not self.use_behavior:
            return 0.0
        x = behavior_vector(bf, self.norm)
        if not self.use_semantic:
            for i, d in enumerate(BEHAVIOR_DIMS):
                if d in ("entropy_norm", "max_tpl_ratio", "n_tpl",
                         "sensitive_ratio"):
                    x[i] = 0.0
        if not self.use_cost:
            for i, d in enumerate(BEHAVIOR_DIMS):
                if d in ("log_cost_rate", "log_avg_cost", "log_max_cost"):
                    x[i] = 0.0
        return self.detector.score(x)

    # ------------------------------------------------------------------
    def behavioral(self, bf):
        terms = {}
        terms["freq"] = self.norm.freq_norm(bf["qps"])
        terms["cost_rate"] = (self.norm.cost_rate_norm(bf["cost_rate"])
                              if self.use_cost else 0.0)
        terms["entropy"] = (self.norm.entropy_deficit(bf["entropy_norm"])
                            if self.use_semantic else 0.0)
        w = dict(config.BEHAVIOR_W)
        if not self.use_cost:
            w["cost_rate"] = 0.0
        if not self.use_semantic:
            w["entropy"] = 0.0
        if not self.use_trust:
            w["trust"] = 0.0
        tot = sum(w.values()) or 1.0
        raw = sum(w[k] * terms.get(k, 0.0) for k in w) / tot
        trust = bf.get("trust", 0.5)
        return _clip01f(0.7 * raw + 0.3 * (1.0 - trust)), raw

    # ------------------------------------------------------------------
    def system_pressure(self, st):
        if not self.use_system:
            return 0.0
        cpu = st.get("cpu", 0.0)
        conn = min(1.0, st.get("active_conn", 0) / 48.0)
        util = st.get("px_util", 0.0)
        return _clip01f(0.4 * cpu + 0.3 * conn + 0.3 * util)

    # ------------------------------------------------------------------
    def evaluate(self, sem, cost_raw, bf, st, anomaly=None):
        a_q = self.anomaly(bf, sem) if anomaly is None else anomaly
        trust = bf.get("trust", 0.5) if self.use_trust else 0.0
        discount = (config.TRUST_DISCOUNT
                    if self.trust_discount is None else self.trust_discount)
        a_eff = a_q * (1.0 - discount * trust)
        b_q, b_raw = self.behavioral(bf)
        s_q = self.system_pressure(st)
        risk = (config.W_ANOMALY * a_eff + config.W_BEHAVIOR * b_q +
                config.W_SYSTEM * s_q)
        risk = _clip01f(risk)
        return {
            "risk": risk,
            "anomaly": a_eff,
            "anomaly_raw": a_q,
            "behavior": b_q,
            "behavior_raw": b_raw,
            "system": s_q,
            "cost_score": self.norm.cost_score(cost_raw) if self.use_cost else 0.0,
        }

    # ------------------------------------------------------------------
    @staticmethod
    def trust_update(trust, b_raw, alpha=None):
        """Trust tracks 1 - b_raw / TRUST_HALF : an identity whose behavioural
        risk reaches TRUST_HALF is considered completely untrusted."""
        a = config.TRUST_ALPHA if alpha is None else alpha
        target = _clip01f(1.0 - b_raw / max(1e-6, config.TRUST_HALF))
        return _clip01f((1 - a) * trust + a * target)


def save_models(path, detector, norm):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        pickle.dump({"detector": detector, "norm": norm.ref}, f)


def load_models(path):
    with open(path, "rb") as f:
        d = pickle.load(f)
    norm = Normalizer()
    norm.ref.update(d["norm"])
    return d["detector"], norm
