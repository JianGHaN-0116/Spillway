"""Feature assembly :  F = [F_s , F_c , F_b , F_r]  and the risk model."""
import json
import math
import os

from . import config


def _clip01(x):
    return 0.0 if x < 0 else (1.0 if x > 1 else x)


class Normalizer:
    """Reference statistics learned from the legitimate calibration run."""

    DEFAULTS = {
        "cost_ref": 15.0,
        "qps_ref": 20.0,
        "cost_rate_ref": 20.0,
        "entropy_p50": 0.6,
        "max_tpl_ref": 0.7,
    }

    def __init__(self, path=None):
        self.ref = dict(self.DEFAULTS)
        if path and os.path.exists(path):
            with open(path) as f:
                self.ref.update(json.load(f))

    def save(self, path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            json.dump(self.ref, f, indent=2)

    # ------------------------------------------------------------------
    def cost_score(self, cost_raw):
        return _clip01(cost_raw / max(1e-6, self.ref["cost_ref"]))

    def freq_norm(self, qps):
        return _clip01(math.log1p(max(0.0, qps)) /
                       math.log1p(max(1e-6, self.ref["qps_ref"])))

    def cost_rate_norm(self, cr):
        return _clip01(math.log1p(max(0.0, cr)) /
                       math.log1p(max(1e-6, self.ref["cost_rate_ref"])))

    def entropy_deficit(self, hn):
        return _clip01(1.0 - hn / max(1e-6, self.ref["entropy_p50"]))


# --------------------------------------------------------------------------
#   Behaviour vector used by the unsupervised detectors
# --------------------------------------------------------------------------
BEHAVIOR_DIMS = [
    "log_qps", "log_cost_rate", "log_avg_cost", "log_max_cost",
    "entropy_norm", "max_tpl_ratio", "n_tpl", "sensitive_ratio",
    "err_ratio", "log_burst",
]


def behavior_vector(bf, norm):
    return [
        math.log1p(bf["qps"]),
        math.log1p(bf["cost_rate"]),
        math.log1p(bf["avg_cost"]),
        math.log1p(bf["max_cost"]),
        bf["entropy_norm"],
        bf["max_tpl_ratio"],
        math.log1p(bf["n_tpl"]),
        bf["sensitive_ratio"],
        bf["err_ratio"],
        math.log1p(bf["burst_ratio"]),
    ]
