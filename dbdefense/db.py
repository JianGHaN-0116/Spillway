"""Engine abstraction: PostgreSQL (default) or MySQL via DASFAA_ENGINE=mysql.

The defence mechanism needs only two primitives from the engine -- a
planner cost estimate at admission time (EXPLAIN) and a bounded execution
pool -- plus a handful of counters for the system-state view.  Every
engine-specific detail lives in this module so that the proxy, the cost
model and the monitor stay engine-agnostic.

Both engines' plan reports are folded into the same accumulator dict that
the composite cost score of ``cost.py`` consumes:
  total_cost  -- the planner's own cost estimate (max over plan blocks)
  seq_rows    -- estimated rows examined by full-table scans
  max_rows    -- largest estimated row count of any plan node
  depth       -- plan nesting depth
plus node-type counters.  The units differ between engines (PG cost units
vs. MySQL query_cost); this is harmless because every deployment
re-fits its normalisation references (cost_ref) on its own calibration
run.
"""
import json
import os

ENGINE = os.environ.get("DASFAA_ENGINE", "pg").lower()


def _empty_acc():
    return {
        "total_cost": 0.0, "startup_cost": 0.0, "plan_rows": 0.0,
        "run_cost": 0.0, "seq_rows": 0.0, "max_rows": 0.0, "max_width": 0.0,
        "depth": 0, "n_nodes": 0, "n_seq": 0, "n_idx": 0, "n_hashjoin": 0,
        "n_nestloop": 0, "n_mergejoin": 0, "n_sort": 0, "n_agg": 0,
        "n_hash": 0, "n_mat": 0, "n_limit": 0, "n_gather": 0,
        # MySQL only: did the plan carry a real cost estimate, and the
        # row-derived synthetic cost used when it did not (DML statements).
        "has_cost": 0, "synth_cost": 0.0,
    }


# =====================================================================
#  PostgreSQL
# =====================================================================
_NODE_KEYS = {
    "Seq Scan": "n_seq",
    "Index Scan": "n_idx",
    "Index Only Scan": "n_idx",
    "Bitmap Heap Scan": "n_idx",
    "Hash Join": "n_hashjoin",
    "Nested Loop": "n_nestloop",
    "Merge Join": "n_mergejoin",
    "Sort": "n_sort",
    "Aggregate": "n_agg",
    "HashAggregate": "n_agg",
    "GroupAggregate": "n_agg",
    "Hash": "n_hash",
    "Materialize": "n_mat",
    "Limit": "n_limit",
    "Gather": "n_gather",
}


def _walk_pg(node, acc, depth=1):
    acc["n_nodes"] += 1
    acc["depth"] = max(acc["depth"], depth)
    ntype = node.get("Node Type", "")
    key = _NODE_KEYS.get(ntype)
    if key:
        acc[key] += 1
    rows = float(node.get("Plan Rows", 0) or 0)
    width = float(node.get("Plan Width", 0) or 0)
    tc = float(node.get("Total Cost", 0) or 0)
    sc = float(node.get("Startup Cost", 0) or 0)
    acc["run_cost"] += max(0.0, tc - sc)
    if ntype == "Seq Scan":
        acc["seq_rows"] += rows
    acc["max_rows"] = max(acc["max_rows"], rows)
    acc["max_width"] = max(acc["max_width"], width)
    acc["total_cost"] = max(acc["total_cost"], tc)
    acc["startup_cost"] = max(acc["startup_cost"], sc)
    acc["plan_rows"] = max(acc["plan_rows"], rows)
    for child in node.get("Plans", []) or []:
        _walk_pg(child, acc, depth + 1)


def _explain_pg(conn, sql):
    acc = _empty_acc()
    cur = conn.cursor()
    cur.execute("EXPLAIN (FORMAT JSON) " + sql)
    plan = cur.fetchone()[0]
    cur.close()
    _walk_pg(plan[0]["Plan"], acc)
    return acc


def _status_pg(conn, dbname):
    cur = conn.cursor()
    cur.execute(
        "SELECT count(*) FILTER (WHERE state='active'), count(*) "
        "FROM pg_stat_activity WHERE backend_type='client backend'")
    a, t = cur.fetchone()
    cur.execute("SELECT sum(xact_commit), sum(blks_hit), sum(blks_read) "
                "FROM pg_stat_database WHERE datname=%s", (dbname,))
    x, h, r = cur.fetchone()
    cur.close()
    return int(a or 0), int(t or 0), int(x or 0), int(h or 0), int(r or 0)


# =====================================================================
#  MySQL  (EXPLAIN FORMAT=JSON)
# =====================================================================
_MY_ACCESS_IDX = ("ref", "eq_ref", "range", "const", "system",
                  "unique_subquery", "index_subquery")
_MY_BLOCKS = ("ordering_operation", "grouping_operation",
              "duplicated_subquery", "query_specification", "windowing",
              "set_operation")


# MySQL exposes no planner cost for DML: `EXPLAIN FORMAT=JSON UPDATE/INSERT/
# DELETE` returns a plan tree with *no* ``cost_info`` at all (only SELECT
# queries carry ``query_cost``).  Rather than let every write score zero --
# which would blind the cost view of the OLTP traffic the defence must also
# protect -- we synthesise a probe cost from the plan's own row estimate,
# using the same per-row unit MySQL charges for an indexed probe against a
# full scan.  Statements with no plan node to estimate (a single-row INSERT)
# take the engine's minimum plan unit.
_MY_SCAN_UNIT = 5.0    # per-row unit charged for a full (ALL) scan
_MY_IDX_UNIT = 1.0     # per-row unit charged for an index access


def _walk_mysql(node, acc, depth=1):
    if isinstance(node, list):
        for x in node:
            _walk_mysql(x, acc, depth)
        return
    if not isinstance(node, dict):
        return
    acc["n_nodes"] += 1
    acc["depth"] = max(acc["depth"], depth)
    # cost: query_block / operation blocks carry cost_info; take the max
    ci = node.get("cost_info")
    if isinstance(ci, dict):
        for k in ("query_cost", "prefix_cost"):
            try:
                acc["total_cost"] = max(acc["total_cost"], float(ci[k]))
                acc["has_cost"] = 1
            except (KeyError, TypeError, ValueError):
                pass
    if "table_name" in node:
        at = node.get("access_type", "")
        try:
            r = float(node.get("rows_examined_per_scan") or 0)
        except (TypeError, ValueError):
            r = 0.0
        if at in ("ALL", "index"):
            # "index" is MySQL's full *index* scan: a scan in every sense
            # that matters to an admission decision.
            acc["n_seq"] += 1
            acc["seq_rows"] += r
            acc["synth_cost"] += r * _MY_SCAN_UNIT
        elif at in _MY_ACCESS_IDX:
            acc["n_idx"] += 1
            acc["synth_cost"] += r * _MY_IDX_UNIT
        acc["max_rows"] = max(acc["max_rows"], r)
        acc["plan_rows"] = max(acc["plan_rows"], r)
    if "nested_loop" in node:
        acc["n_nestloop"] += 1
        _walk_mysql(node["nested_loop"], acc, depth + 1)
    for k in _MY_BLOCKS:
        if k in node:
            if k == "ordering_operation":
                acc["n_sort"] += 1
            elif k == "grouping_operation":
                acc["n_agg"] += 1
            _walk_mysql(node[k], acc, depth)
    if "table" in node:
        _walk_mysql(node["table"], acc, depth)


def _explain_mysql(conn, sql):
    acc = _empty_acc()
    cur = conn.cursor()
    cur.execute("EXPLAIN FORMAT=JSON " + sql)
    raw = cur.fetchone()[0]
    cur.close()
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode("utf-8")
    payload = json.loads(raw) if isinstance(raw, str) else raw
    _walk_mysql(payload.get("query_block", {}), acc)
    if not acc["has_cost"]:
        # no SELECT cost estimate (a DML statement): synthesise from row counts
        acc["total_cost"] = max(1.0, acc["synth_cost"])
    return acc


def _status_mysql(conn):
    cur = conn.cursor()
    cur.execute("SHOW GLOBAL STATUS")
    st = {}
    for k, v in cur.fetchall():
        try:
            st[k] = float(v)
        except (TypeError, ValueError):
            st[k] = 0.0
    cur.close()
    active = st.get("Threads_running", 0.0)
    total = st.get("Threads_connected", 0.0)
    # ``Com_commit`` / ``Com_rollback`` count *explicit* COMMIT/ROLLBACK
    # statements only, so under autocommit -- how the proxy runs -- both stay
    # at zero while the server executes thousands of statements a second.
    # ``Queries`` is the counter that tracks statements actually executed and
    # is therefore the MySQL analogue of PostgreSQL's ``xact_commit``.
    xact = st.get("Queries", 0.0)
    hits = st.get("Innodb_buffer_pool_read_requests", 0.0)
    reads = st.get("Innodb_buffer_pool_reads", 0.0)
    return int(active), int(total), xact, hits, reads


# =====================================================================
#  Public interface
# =====================================================================
if ENGINE == "mysql":
    import pymysql

    _MY_CONF = dict(
        host=os.environ.get("DASFAA_MYSQL_HOST", "127.0.0.1"),
        port=int(os.environ.get("DASFAA_MYSQL_PORT", "3306")),
        user=os.environ.get("DASFAA_MYSQL_USER", "dasfaa"),
        password=os.environ.get("DASFAA_MYSQL_PASSWORD", ""),
        database=os.environ.get("DASFAA_MYSQL_DATABASE"),
        charset="utf8mb4", autocommit=True,
    )

    def connect(admin=False):
        return pymysql.connect(**_MY_CONF)

    def session_tune(conn):
        cur = conn.cursor()
        cur.execute("SET SESSION max_execution_time = 60000")
        cur.close()

    def explain(conn, sql):
        return _explain_mysql(conn, sql)

    def status_totals(conn):
        return _status_mysql(conn)
else:
    import psycopg2

    from . import config

    def connect(admin=False):
        c = psycopg2.connect(config.DSN_ADMIN if admin else config.DSN)
        c.autocommit = True
        return c

    def session_tune(conn):
        cur = conn.cursor()
        cur.execute("SET statement_timeout = 60000")
        cur.close()

    def explain(conn, sql):
        return _explain_pg(conn, sql)

    def status_totals(conn):
        return _status_pg(conn, config.PG_DB)
