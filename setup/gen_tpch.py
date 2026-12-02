#!/usr/bin/env python3
"""Generate TPC-H data with DuckDB and export to CSV for PostgreSQL COPY."""
import os, sys, time, duckdb

SF = float(sys.argv[1]) if len(sys.argv) > 1 else 3.0
OUT = sys.argv[2] if len(sys.argv) > 2 else "/root/dasfaa/data/csv"
os.makedirs(OUT, exist_ok=True)

T = time.time()
con = duckdb.connect()
con.execute("SET threads TO 32")
con.execute("SET memory_limit='48GB'")
con.execute("SET preserve_insertion_order=false")
print("[gen] installing tpch extension ...", flush=True)
con.execute("INSTALL tpch; LOAD tpch;")
print("[gen] dbgen sf=%s ..." % SF, flush=True)
con.execute("CALL dbgen(sf=%s)" % SF)

tables = ["region", "nation", "part", "supplier", "partsupp",
          "customer", "orders", "lineitem"]
for t in tables:
    n = con.execute("SELECT count(*) FROM %s" % t).fetchone()[0]
    print("  %-10s rows=%d" % (t, n), flush=True)

print("[gen] exporting CSV ...", flush=True)
for t in tables:
    p = os.path.join(OUT, t + ".csv")
    con.execute("COPY (SELECT * FROM %s) TO '%s' (FORMAT CSV, HEADER false, "
                "DELIMITER '|', QUOTE '\"', ESCAPE '\"', NULL '')" % (t, p))
    print("  wrote %s (%.1f MB)" % (p, os.path.getsize(p) / 1e6), flush=True)

print("[gen] done in %.1fs" % (time.time() - T))
