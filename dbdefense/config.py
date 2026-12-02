"""Configuration constants for the DASFAA 2027 experimental platform."""
import os

# Resolve the repository from the environment when running experiments on a
# server, otherwise derive it from this module.  The old absolute path made
# calibration and aggregation silently target a different checkout.
_HERE = os.path.dirname(os.path.abspath(__file__))
_CANDIDATES = [os.path.abspath(os.path.join(_HERE, "..")),
               os.path.abspath(os.path.join(_HERE, "..", ".."))]
_DEFAULT_ROOT = next((p for p in _CANDIDATES if os.path.isdir(
    os.path.join(p, "paper")) and os.path.isdir(os.path.join(p, "results"))),
    _CANDIDATES[-1])
ROOT = os.path.abspath(os.environ.get("DASFAA_ROOT", _DEFAULT_ROOT))

# ---------------------------------------------------------------- database
PG_HOST = "/var/run/postgresql"
PG_DB = "dasfaa"
PG_USER = "postgres"
DSN = "host=%s dbname=%s user=%s" % (PG_HOST, PG_DB, PG_USER)
DSN_ADMIN = "host=%s dbname=postgres user=%s" % (PG_HOST, PG_USER)

# ---------------------------------------------------------------- proxy
PROXY_HOST = "127.0.0.1"
PROXY_PORT = int(os.environ.get("DASFAA_PROXY_PORT", "9100"))

# ---------------------------------------------------------------- admission
# total number of concurrent queries the DBMS is allowed to run
DB_CONCURRENCY = int(os.environ.get("DASFAA_CONCURRENCY", "16"))

# reserved share of DB_CONCURRENCY for the high / medium priority queues
RESERVE_H = 0.50
RESERVE_M = 0.35
CAP_L_MIN = 2

# intra-queue cost isolation: share of a queue's capacity reserved for
# *cheap* queries (protects OLTP latency from expensive analytical queries)
FAST_SHARE = 0.40
# cost score above which a query is considered "expensive"
COST_SPLIT = 0.35

# Bounded admission queues.  A defence proxy must fail fast: admitting a
# query that can only be served tens of seconds later wastes the very
# resource it is trying to protect.
QUEUE_DEPTH_H = 2000
QUEUE_DEPTH_M = 600
QUEUE_DEPTH_L = 200
QUEUE_WAIT_TIMEOUT = 40.0       # seconds; waiting queries are dropped

# ---------------------------------------------------------------- behaviour
WINDOW = 60.0                    # sliding-window length (seconds)

# ---------------------------------------------------------------- risk model
# Environment overrides exist for the W2 sensitivity sweep (reviewer question
# "how were the weights / allowance bounds chosen?"); the shipped values are
# the defaults, so an unset environment reproduces the paper exactly.
W_ANOMALY = float(os.environ.get("DASFAA_W_ANOM", "0.45"))
W_BEHAVIOR = float(os.environ.get("DASFAA_W_BEH", "0.40"))
W_SYSTEM = float(os.environ.get("DASFAA_W_SYS", "0.15"))

BEHAVIOR_W = {                   # weights inside the behavioural risk term
    "freq": 0.30,
    "cost_rate": 0.25,
    "entropy": 0.15,
    "trust": 0.30,
}

# A trusted identity is allowed to look statistically unusual: expensive but
# legitimate analytical work is a genuine outlier in the behaviour space, and
# penalising it would be exactly the cost-blindness this work argues against.
TRUST_DISCOUNT = float(os.environ.get("DASFAA_TRUST_DISCOUNT", "0.50"))
TRUST_ALPHA = 0.08
# behavioural risk at which an identity is considered fully untrusted
TRUST_HALF = 0.50

THETA_LOW = 0.35                 # risk < THETA_LOW  -> queue H
THETA_HIGH = 0.65                # risk >= THETA_HIGH -> queue L

# ---------------------------------------------------------------- controller
RATE_MAX = 4000.0                # token-bucket ceiling for queue L (qps)
RATE_MIN = 5.0
CONTROL_INTERVAL = 1.0

# ------------------------------------------------------- per-identity gating
# An identity whose trust has fallen below TRUST_GATE is "degraded" and is
# held to a per-identity allowance in the medium and low bands.  The medium
# band carried no gate at all, which is what let the semantic-repetition
# flood in E7 be admitted and then degrade the DBMS for every legitimate
# query: a template that costs 17 ms standalone becomes a contention
# amplifier at high concurrency, and the proxy's own bookkeeping for the
# admitted flood starves its event loop.  The allowance is per identity and
# scales with trust, so a legitimate burst (a few q/s per user) is untouched
# while a flood from a handful of identities collapses to IDQPS_MIN each.
# IDQPS_MIN is deliberately above a single user's burst rate (a 6x flash sale
# on 400 users is ~3.3 q/s per user): an allowance lower than that clips
# legitimate bursts, which is the one thing this design must never do.
TRUST_GATE = 0.35
IDQPS_MIN = float(os.environ.get("DASFAA_IDQPS_MIN", "8.0"))   # q/s at zero trust
IDQPS_MAX = float(os.environ.get("DASFAA_IDQPS_MAX", "20.0"))  # q/s at full trust

# ---------------------------------------------------------------- files
MODEL_DIR = os.path.join(ROOT, "models")
RESULT_DIR = os.path.join(ROOT, "results")
FIG_DIR = os.path.join(ROOT, "results", "figures")
LOG_DIR = os.path.join(ROOT, "results", "raw")

# ------------------------------------------------- planner work budget
# The proxy consults the planner once per unseen query *structure*.  Without a
# bound, a flood of novel templates buys one synchronous EXPLAIN per request
# and stalls the proxy without ever straining the DBMS, so the planner calls
# themselves are rationed.  COST_REF is the fallback budget for a structure we
# have not been able to plan.
EXPLAIN_QPS_MAX = 100.0
COST_REF = 14.0

# Per-identity allowance for *query structures* the proxy has never seen.  A
# legitimate application repeats the statements its ORM or reporting tool
# issues, so its novelty rate is near zero after warm-up; a template-churn
# flood needs a new structure for every request.  Bounding novelty per identity
# bounds the planner work (NOVELTY_QPS x identities) and keeps cheap unvetted
# traffic out of the queues that legitimate analytical work depends on.
NOVELTY_QPS = 2.0

# Group-aware protection for rotating and Sybil identities.
GROUP_WINDOW = 60.0
GROUP_SIM_THRESHOLD = float(os.environ.get("DASFAA_GROUP_SIM_THRESHOLD", "0.72"))
GROUP_QPS_BASE = float(os.environ.get("DASFAA_GROUP_QPS_BASE", "20.0"))
GROUP_QPS_SQRT = float(os.environ.get("DASFAA_GROUP_QPS_SQRT", "8.0"))
GROUP_NOVELTY_QPS = float(os.environ.get("DASFAA_GROUP_NOVELTY_QPS", "4.0"))

# Pressure-aware threshold slopes.
PRESSURE_ALPHA = float(os.environ.get("DASFAA_PRESSURE_ALPHA", "0.18"))
PRESSURE_BETA = float(os.environ.get("DASFAA_PRESSURE_BETA", "0.20"))

# Group-aware protection for rotating and Sybil identities.  Related
# identities share a sublinear budget; the graph is maintained by the proxy
# from short-lived behavioural signatures.
GROUP_WINDOW = 60.0
GROUP_SIM_THRESHOLD = float(os.environ.get("DASFAA_GROUP_SIM_THRESHOLD", "0.72"))
GROUP_QPS_BASE = float(os.environ.get("DASFAA_GROUP_QPS_BASE", "20.0"))
GROUP_QPS_SQRT = float(os.environ.get("DASFAA_GROUP_QPS_SQRT", "8.0"))
GROUP_NOVELTY_QPS = float(os.environ.get("DASFAA_GROUP_NOVELTY_QPS", "4.0"))

# Pressure-aware thresholds.  The bounded slope prevents threshold
# oscillation while allowing early containment when queues or tails grow.
PRESSURE_ALPHA = float(os.environ.get("DASFAA_PRESSURE_ALPHA", "0.18"))
PRESSURE_BETA = float(os.environ.get("DASFAA_PRESSURE_BETA", "0.20"))
PRESSURE_MIN = 0.0
PRESSURE_MAX = 1.0

# Guarded churn runs keep separate, larger H/M buffers so legitimate traffic
# can wait through an attack burst without changing the attack-facing L cap.
GUARD_QUEUE_DEPTH_H = int(os.environ.get("DASFAA_GUARD_QUEUE_H", "3200"))
GUARD_QUEUE_DEPTH_M = int(os.environ.get("DASFAA_GUARD_QUEUE_M", "1400"))
GUARD_GROUP_CONFIRM_WINDOWS = int(os.environ.get(
    "DASFAA_GROUP_CONFIRM_WINDOWS", "2"))
GUARD_GROUP_CONFIRM_INTERVAL = float(os.environ.get(
    "DASFAA_GROUP_CONFIRM_INTERVAL", "5.0"))
GUARD_GROUP_MIN_MEMBERS = int(os.environ.get(
    "DASFAA_GROUP_MIN_MEMBERS", "3"))
GUARD_GROUP_MIN_CHURN = int(os.environ.get(
    "DASFAA_GROUP_MIN_CHURN", "10"))
GUARD_GROUP_PRESSURE = float(os.environ.get(
    "DASFAA_GROUP_PRESSURE", "0.45"))
GUARD_NOVELTY_CAP = float(os.environ.get("DASFAA_NOVELTY_CAP", "0.50"))
GUARD_HYSTERESIS = float(os.environ.get("DASFAA_HYSTERESIS", "0.05"))
CHURN_SHORT_WINDOW = float(os.environ.get(
    "DASFAA_CHURN_SHORT_WINDOW", "5.0"))

# tables carrying PII / financial data -> "sensitive" semantic feature
SENSITIVE_TABLES = {"users", "customers", "transactions", "orders"}
