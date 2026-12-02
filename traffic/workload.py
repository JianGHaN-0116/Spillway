"""Query templates for the legitimate and malicious workloads.

Every entry is  (name, callable(rng) -> sql).
Legitimate traffic is issued by a large population of virtual users, each of
which mixes several templates (high template entropy).
Attack traffic is issued by a small set of identities, each repeating a single
template (low template entropy, high concentration).

The template pool is engine-agnostic except for three statements that use
PostgreSQL-specific syntax (nextval, INTERVAL '%d days', DATE_TRUNC); for
MySQL (DASFAA_ENGINE=mysql) standard-SQL equivalents are substituted so that
the same workload definition runs against both engines.
"""
import datetime
import os
import random
import re

MAX_USER = 500000
MAX_ORDER = 2000000
MAX_PRODUCT = 50000
MAX_CUST = 200000

MYSQL = os.environ.get("DASFAA_ENGINE", "pg").lower() == "mysql"

_SEGMENTS = ["BUILDING", "AUTOMOBILE", "FURNITURE", "MACHINERY", "HOUSEHOLD"]
_REGIONS = ["ASIA", "EUROPE", "AMERICA", "MIDDLE EAST", "AFRICA"]
_SHIPMODES = ["AIR", "REG AIR", "MAIL", "RAIL", "SHIP", "TRUCK", "FOB"]
_PTYPES = ["STANDARD", "SMALL", "MEDIUM", "LARGE", "ECONOMY", "PROMO"]

_log_id = [10000000]


def _log_id_next():
    _log_id[0] += 1
    return _log_id[0]


# --- engine-conditional templates -------------------------------------
if MYSQL:
    # AUTO_INCREMENT supplies the id; no sequence object exists in MySQL.
    _OLTP_APPEND_LOG = (
        "oltp_append_log",
        lambda r: "INSERT INTO oltp.logs (user_id, level, message, created_at) "
                  "VALUES (%d, %d, 'event %d', now())"
                  % (r.randint(1, MAX_USER), r.randint(0, 3), r.randint(1, 1000)))
    _OLAP_PRICING_SUMMARY = (
        "olap_pricing_summary",
        lambda r: "SELECT l_returnflag, l_linestatus, SUM(l_quantity) AS sum_qty, "
                  "SUM(l_extendedprice) AS sum_base, "
                  "SUM(l_extendedprice * (1 - l_discount)) AS sum_disc, "
                  "AVG(l_quantity), COUNT(*) AS cnt "
                  "FROM tpch.lineitem WHERE l_shipdate <= DATE_SUB('1998-12-01', INTERVAL %d DAY) "
                  "GROUP BY l_returnflag, l_linestatus ORDER BY l_returnflag, l_linestatus"
                  % r.randint(60, 120))
    _OLAP_REVENUE_TREND = (
        "olap_revenue_trend",
        lambda r: "SELECT c_mktsegment, DATE_FORMAT(o_orderdate, '%Y-%m-01') AS m, "
                  "SUM(l_extendedprice * (1 - l_discount)) AS revenue "
                  "FROM tpch.lineitem l JOIN tpch.orders o ON l.l_orderkey = o.o_orderkey "
                  "JOIN tpch.customer c ON o.o_custkey = c.c_custkey "
                  "WHERE o_orderdate BETWEEN '1995-01-01' AND '1996-06-30' "
                  "GROUP BY 1, 2 ORDER BY 1, 2")
else:
    _OLTP_APPEND_LOG = (
        "oltp_append_log",
        lambda r: "INSERT INTO oltp.logs (id, user_id, level, message, created_at) "
                  "VALUES (nextval('oltp.logs_id_seq'), %d, %d, 'event %d', now())"
                  % (r.randint(1, MAX_USER), r.randint(0, 3), r.randint(1, 1000)))
    _OLAP_PRICING_SUMMARY = (
        "olap_pricing_summary",
        lambda r: "SELECT l_returnflag, l_linestatus, SUM(l_quantity) AS sum_qty, "
                  "SUM(l_extendedprice) AS sum_base, "
                  "SUM(l_extendedprice * (1 - l_discount)) AS sum_disc, "
                  "AVG(l_quantity), COUNT(*) AS cnt "
                  "FROM tpch.lineitem WHERE l_shipdate <= DATE '1998-12-01' - INTERVAL '%d days' "
                  "GROUP BY l_returnflag, l_linestatus ORDER BY l_returnflag, l_linestatus"
                  % r.randint(60, 120))
    _OLAP_REVENUE_TREND = (
        "olap_revenue_trend",
        lambda r: "SELECT c_mktsegment, DATE_TRUNC('month', o_orderdate) AS m, "
                  "SUM(l_extendedprice * (1 - l_discount)) AS revenue "
                  "FROM tpch.lineitem l JOIN tpch.orders o ON l.l_orderkey = o.o_orderkey "
                  "JOIN tpch.customer c ON o.o_custkey = c.c_custkey "
                  "WHERE o_orderdate BETWEEN DATE '1995-01-01' AND DATE '1996-06-30' "
                  "GROUP BY 1, 2 ORDER BY 1, 2")


# =====================================================================
#  legitimate OLTP  (low cost, high frequency)
# =====================================================================
OLTP = [
    ("oltp_user_by_id",
     lambda r: "SELECT id, name, email, region, status, balance FROM oltp.users "
               "WHERE id = %d" % r.randint(1, MAX_USER)),

    ("oltp_products_by_cat",
     lambda r: "SELECT id, name, price, stock FROM oltp.products "
               "WHERE category_id = %d LIMIT 20" % r.randint(1, 50)),

    ("oltp_user_orders",
     lambda r: "SELECT id, status, amount, created_at FROM oltp.orders "
               "WHERE user_id = %d ORDER BY created_at DESC LIMIT 10"
               % r.randint(1, MAX_USER)),

    ("oltp_order_basket",
     lambda r: "SELECT oi.product_id, SUM(oi.qty * oi.price) AS total "
               "FROM oltp.order_items oi JOIN oltp.orders o ON oi.order_id = o.id "
               "WHERE o.user_id = %d GROUP BY oi.product_id"
               % r.randint(1, MAX_USER)),

    ("oltp_update_order",
     lambda r: "UPDATE oltp.orders SET status = %d WHERE id = %d"
               % (r.randint(0, 4), r.randint(1, MAX_ORDER))),

    _OLTP_APPEND_LOG,

    ("oltp_user_logs",
     lambda r: "SELECT count(*) FROM oltp.logs WHERE user_id = %d AND level = %d"
               % (r.randint(1, MAX_USER), r.randint(0, 3))),

    ("oltp_transactions",
     lambda r: "SELECT id, order_id, amount, ttype, created_at FROM oltp.transactions "
               "WHERE user_id = %d ORDER BY created_at DESC LIMIT 10"
               % r.randint(1, MAX_USER)),

    ("oltp_price_range",
     lambda r: "SELECT name, price, stock FROM oltp.products "
               "WHERE price BETWEEN %d AND %d LIMIT 50"
               % (r.randint(10, 1900), r.randint(20, 2000))),

    ("oltp_customer_seg",
     lambda r: "SELECT id, name, acctbal, nation FROM oltp.customers "
               "WHERE mktsegment = '%s' LIMIT 20" % r.choice(_SEGMENTS)),

    ("oltp_order_items",
     lambda r: "SELECT product_id, qty, price FROM oltp.order_items "
               "WHERE order_id = %d" % r.randint(1, MAX_ORDER)),

    ("oltp_user_balance",
     lambda r: "SELECT u.id, u.balance, COUNT(o.id) AS n_orders "
               "FROM oltp.users u LEFT JOIN oltp.orders o ON o.user_id = u.id "
               "WHERE u.id = %d GROUP BY u.id, u.balance" % r.randint(1, MAX_USER)),
]

# =====================================================================
#  legitimate OLAP  (high cost, low frequency)
# =====================================================================
OLAP = [
    _OLAP_PRICING_SUMMARY,

    ("olap_shipping_priority",
     lambda r: "SELECT l_orderkey, SUM(l_extendedprice * (1 - l_discount)) AS revenue, "
               "o_orderdate, o_shippriority "
               "FROM tpch.customer, tpch.orders, tpch.lineitem "
               "WHERE c_mktsegment = '%s' AND c_custkey = o_custkey "
               "AND l_orderkey = o_orderkey AND o_orderdate < DATE '1995-03-%02d' "
               "AND l_shipdate > DATE '1995-03-%02d' "
               "GROUP BY l_orderkey, o_orderdate, o_shippriority "
               "ORDER BY revenue DESC LIMIT 10"
               % (r.choice(_SEGMENTS), r.randint(1, 28), r.randint(1, 28))),

    ("olap_market_share",
     lambda r: "SELECT n_name, SUM(l_extendedprice * (1 - l_discount)) AS revenue "
               "FROM tpch.customer, tpch.orders, tpch.lineitem, tpch.supplier, "
               "tpch.nation, tpch.region "
               "WHERE c_custkey = o_custkey AND l_orderkey = o_orderkey "
               "AND l_suppkey = s_suppkey AND c_nationkey = s_nationkey "
               "AND s_nationkey = n_nationkey AND n_regionkey = r_regionkey "
               "AND r_name = '%s' AND o_orderdate BETWEEN DATE '1995-01-01' "
               "AND DATE '1996-12-31' GROUP BY n_name ORDER BY revenue DESC"
               % r.choice(_REGIONS)),

    ("olap_part_agg",
     lambda r: "SELECT l_partkey, SUM(l_quantity) AS q, AVG(l_extendedprice) AS avg_p, "
               "COUNT(*) AS n FROM tpch.lineitem "
               "WHERE l_shipdate BETWEEN DATE '1994-01-01' AND DATE '1996-12-31' "
               "GROUP BY l_partkey ORDER BY q DESC LIMIT 100"),

    ("olap_supply_cost",
     lambda r: "SELECT p_type, COUNT(DISTINCT ps_suppkey) AS suppliers, "
               "SUM(ps_supplycost * ps_availqty) AS value "
               "FROM tpch.partsupp ps JOIN tpch.part p ON ps.ps_partkey = p.p_partkey "
               "WHERE p_type LIKE '%s%%' GROUP BY p_type ORDER BY value DESC LIMIT 20"
               % r.choice(_PTYPES)),

    _OLAP_REVENUE_TREND,

    ("olap_shipmode",
     lambda r: "SELECT l_shipmode, COUNT(*) AS n, SUM(l_quantity) AS q "
               "FROM tpch.lineitem WHERE l_shipdate BETWEEN DATE '1995-01-01' "
               "AND DATE '1996-12-31' GROUP BY l_shipmode ORDER BY n DESC"),

    ("olap_region_sales",
     lambda r: "SELECT u.region, COUNT(*) AS n_orders, AVG(o.amount) AS avg_amount, "
               "SUM(o.amount) AS revenue FROM oltp.orders o "
               "JOIN oltp.users u ON o.user_id = u.id "
               "WHERE o.created_at BETWEEN '2023-06-01' AND '2024-06-01' "
               "GROUP BY u.region ORDER BY revenue DESC"),

    ("olap_category_sales",
     lambda r: "SELECT p.category_id, COUNT(DISTINCT o.user_id) AS buyers, "
               "SUM(oi.qty * oi.price) AS revenue "
               "FROM oltp.order_items oi JOIN oltp.products p ON oi.product_id = p.id "
               "JOIN oltp.orders o ON oi.order_id = o.id "
               "WHERE o.status = %d GROUP BY p.category_id ORDER BY revenue DESC LIMIT 20"
               % r.randint(0, 4)),

    ("olap_top_customers",
     lambda r: "SELECT c.id, c.name, c.mktsegment, COUNT(o.id) AS n, SUM(o.amount) AS total "
               "FROM oltp.customers c JOIN oltp.orders o ON o.customer_id = c.id "
               "WHERE o.created_at > '2024-01-01' GROUP BY c.id, c.name, c.mktsegment "
               "ORDER BY total DESC LIMIT 50"),
]

# =====================================================================
#  malicious traffic
# =====================================================================
ATTACK = {
    # A : semantically trivial queries at extreme rate  (classic QPS flood).
    #     Single table, no join, tiny result set - the query *looks* harmless
    #     to a cost-unaware defender, but the predicate is not indexed, so
    #     each execution performs a partial sequential scan.
    "low_cost": [
        ("atk_scan_users",
         lambda r: (lambda a: "SELECT id, name, email, region, balance "
                              "FROM oltp.users WHERE balance BETWEEN %d AND %d LIMIT 20"
                              % (a, a + 50))(r.randint(10, 99800))),
        ("atk_point",
         lambda r: "SELECT id, name, email, region FROM oltp.users WHERE id = %d"
                   % r.randint(1, MAX_USER)),
    ],
    # B : expensive analytical queries at high rate
    "high_cost": [
        ("atk_heavy_agg",
         lambda r: "SELECT l_partkey, SUM(l_quantity) AS q, AVG(l_extendedprice) AS avg_p, "
                   "COUNT(*) AS n FROM tpch.lineitem "
                   "WHERE l_shipdate BETWEEN DATE '1994-01-01' AND DATE '1996-12-31' "
                   "GROUP BY l_partkey ORDER BY q DESC LIMIT 100"),
        ("atk_heavy_join",
         lambda r: "SELECT COUNT(*) AS n, SUM(l.l_extendedprice) AS s "
                   "FROM tpch.orders o JOIN tpch.lineitem l ON o.o_orderkey = l.l_orderkey "
                   "JOIN tpch.customer c ON o.o_custkey = c.c_custkey "
                   "WHERE c.c_mktsegment = '%s' AND l.l_shipdate > DATE '1995-01-01'"
                   % r.choice(_SEGMENTS)),
        ("atk_cross_agg",
         lambda r: "SELECT u.region, COUNT(*) AS n, SUM(o.amount) AS s "
                   "FROM oltp.orders o JOIN oltp.users u ON o.user_id = u.id "
                   "WHERE o.created_at BETWEEN '2023-01-01' AND '2025-01-01' "
                   "GROUP BY u.region ORDER BY s DESC"),
    ],
    # C : repeated probing of one sensitive resource
    "semantic_repeat": [
        ("atk_scrape_users",
         lambda r: (lambda a: "SELECT id, name, email, balance, created_at "
                              "FROM oltp.users WHERE id BETWEEN %d AND %d" % (a, a + 5000)
                    )(r.randint(1, MAX_USER - 500))),
    ],
    # D : low-rate but expensive  (slow flood, evades QPS thresholds)
    "slow_flood": [
        ("atk_slow_heavy",
         lambda r: "SELECT l_partkey, SUM(l_quantity) AS q, COUNT(*) AS n "
                   "FROM tpch.lineitem WHERE l_shipdate BETWEEN DATE '1993-01-01' "
                   "AND DATE '1997-12-31' GROUP BY l_partkey ORDER BY q DESC LIMIT 200"),
        ("atk_slow_join",
         lambda r: "SELECT n.n_name, COUNT(*) AS n, SUM(l.l_extendedprice) AS s "
                   "FROM tpch.lineitem l JOIN tpch.supplier s ON l.l_suppkey = s.s_suppkey "
                   "JOIN tpch.nation n ON s.s_nationkey = n.n_nationkey "
                   "GROUP BY n.n_name ORDER BY s DESC"),
    ],
    # F : adaptive - rotating identities that issue a *legitimate* workload mix.
    #     The template pool is the ordinary user mix (80% transactional, 20%
    #     analytical), so neither the semantic nor the cost features carry an
    #     attacker signature, and rotating the identities keeps each one's
    #     sliding window looking like that of an unremarkable user.  The only
    #     signal left is aggregate load that no single identity accounts for.
    "adaptive": list(OLTP) + list(OLAP[:3]),
    # H : cover traffic for the trust-farming experiment (W4b).  Pure OLTP at
    #     a legitimate per-identity rate, issued from the *attacker* uid range
    #     -- indistinguishable from an ordinary user, which is the point: it is
    #     the best possible trust-farming strategy.
    "cover": list(OLTP),
    # G : template churn - every request is *structurally* new, so the
    #     proxy's per-template cost cache never hits.  The queries themselves
    #     are cheap; the attack aims at the defence's control plane rather
    #     than at the DBMS: unless the planner work is bounded, each request
    #     buys a synchronous EXPLAIN before it can even be scored.
    "template_churn": [
        ("atk_churn_users", lambda r: _churn_users(r)),
        ("atk_churn_orders", lambda r: _churn_orders(r)),
    ],
}

_CHURN_USER_COLS = ["id", "name", "email", "region", "status", "balance",
                    "created_at"]
_CHURN_ORDER_COLS = ["id", "user_id", "customer_id", "status", "amount",
                     "created_at"]


def _churn_users(r):
    cols = sorted(r.sample(_CHURN_USER_COLS, r.randint(1, len(_CHURN_USER_COLS))))
    where = ["id = %d" % r.randint(1, MAX_USER)]
    if r.random() < 0.5:
        where.append("status = %d" % r.randint(0, 4))
    if r.random() < 0.5:
        where.append("region = '%s'" % r.choice(_REGIONS))
    if r.random() < 0.3:
        where.append("balance > %d" % r.randint(0, 50000))
    tail = ""
    if r.random() < 0.4:
        tail = " ORDER BY %s" % r.choice(cols)
    return ("SELECT %s FROM oltp.users WHERE %s%s LIMIT %d"
            % (", ".join(cols), " AND ".join(where), tail,
               r.choice((1, 5, 10, 20, 50))))


def _churn_orders(r):
    cols = sorted(r.sample(_CHURN_ORDER_COLS,
                           r.randint(1, len(_CHURN_ORDER_COLS))))
    where = ["user_id = %d" % r.randint(1, MAX_USER)]
    if r.random() < 0.5:
        where.append("status = %d" % r.randint(0, 4))
    if r.random() < 0.4:
        where.append("amount > %d" % r.randint(0, 5000))
    tail = ""
    if r.random() < 0.4:
        tail = " ORDER BY %s DESC" % r.choice(cols)
    return ("SELECT %s FROM oltp.orders WHERE %s%s LIMIT %d"
            % (", ".join(cols), " AND ".join(where), tail,
               r.choice((1, 5, 10, 20, 50))))


def attack_templates(kind):
    if kind == "mixed":
        out = []
        for k in ("low_cost", "high_cost", "semantic_repeat", "slow_flood"):
            out.extend(ATTACK[k])
        return out
    return ATTACK[kind]


def pick(pool, rng):
    name, fn = rng.choice(pool)
    return name, fn(rng)


# --- engine adaptation of the generated SQL ---------------------------
# Most templates are plain SQL and run verbatim on both engines; a handful
# use PostgreSQL's typed-date literal (``DATE '1995-03-01'``).  MySQL 8
# rejects that spelling.  Rather than fork every template, the generated
# statement is rewritten at the single point where it leaves the workload
# definition, so the two engines are issued *the same logical query*.
_DATE_LITERAL = re.compile(r"\bDATE\s+'(\d{4}-\d{2}-\d{2})'")
_INTERVAL_LITERAL = re.compile(r"INTERVAL\s+'(\d+)\s+days?'", re.IGNORECASE)


def adapt(sql):
    """Rewrite a generated statement into the active engine's dialect."""
    if not MYSQL:
        return sql
    sql = _DATE_LITERAL.sub(r"'\1'", sql)
    sql = _INTERVAL_LITERAL.sub(r"INTERVAL \1 DAY", sql)
    return sql
