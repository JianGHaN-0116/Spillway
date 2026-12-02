#!/usr/bin/env python3
"""Generate the deterministic OLTP dataset as CSV files for MySQL LOAD DATA.

Mirrors setup/oltp_data.sql (PostgreSQL generate_series + setseed): same
table shapes, cardinalities and value ranges, produced with a fixed Python
seed so the dataset is reproducible.  Writes to /root/dasfaa/data/csv_mysql.
"""
import os
import random
import sys

OUT = sys.argv[1] if len(sys.argv) > 1 else "/root/dasfaa/data/csv_mysql"
os.makedirs(OUT, exist_ok=True)

rng = random.Random(20270420)

REGIONS = ["east", "west", "north", "south", "central"]
SEGMENTS = ["BUILDING", "AUTOMOBILE", "FURNITURE", "MACHINERY", "HOUSEHOLD"]
NATIONS = ["CHINA", "INDIA", "JAPAN", "KOREA", "VIETNAM", "THAILAND",
           "INDONESIA", "BRAZIL"]


def dts(base_y, base_m, base_d, days):
    """YYYY-MM-DD + N days -> 'YYYY-MM-DD HH:MM:SS'."""
    import datetime
    d0 = datetime.date(base_y, base_m, base_d)
    d1 = d0 + datetime.timedelta(days=days)
    return "%s %02d:%02d:%02d" % (d1, rng.randint(0, 23),
                                  rng.randint(0, 59), rng.randint(0, 59))


def w(name, header_rows, n_hint=None):
    p = os.path.join(OUT, name)
    f = open(p, "w", buffering=1 << 22)
    print("  writing %-20s (~%s rows)" % (name, n_hint or "?"), flush=True)
    return f


# ---- categories : 50 ------------------------------------------------
with w("categories.csv", None, 50) as f:
    for i in range(1, 51):
        f.write("%d|category_%d\n" % (i, i))

# ---- users : 500k ----------------------------------------------------
with w("users.csv", None, "500k") as f:
    for i in range(1, 500001):
        f.write("%d|user_%d|user%d@example.com|%s|%d|%.2f|%s\n" % (
            i, i, i, REGIONS[i % 5], i % 4, rng.random() * 100000,
            dts(2021, 1, 1, rng.random() * 1500)))

# ---- customers : 200k -------------------------------------------------
with w("customers.csv", None, "200k") as f:
    for i in range(1, 200001):
        f.write("%d|customer_%d|%s|%s|%.2f|%s\n" % (
            i, i, SEGMENTS[i % 5], NATIONS[i % 8], rng.random() * 90000,
            dts(2021, 1, 1, rng.random() * 1500)))

# ---- products : 50k ---------------------------------------------------
with w("products.csv", None, "50k") as f:
    for i in range(1, 50001):
        f.write("%d|product_%d|%d|%.2f|%d|%s\n" % (
            i, i, 1 + i % 50, 10 + rng.random() * 1990,
            rng.randint(0, 5000), dts(2023, 1, 1, rng.random() * 800)))

# ---- orders : 2M -----------------------------------------------------
with w("orders.csv", None, "2M") as f:
    for i in range(1, 2000001):
        f.write("%d|%d|%d|%d|%.2f|%s\n" % (
            i, 1 + i % 500000, 1 + i % 200000, i % 5,
            20 + rng.random() * 4980, dts(2023, 1, 1, rng.random() * 900)))

# ---- order_items : 6M -------------------------------------------------
with w("order_items.csv", None, "6M") as f:
    for i in range(1, 6000001):
        f.write("%d|%d|%d|%d|%.2f\n" % (
            i, 1 + i % 2000000, 1 + (i * 7919) % 50000,
            1 + i % 9, 5 + rng.random() * 995))

# ---- transactions : 1M ------------------------------------------------
with w("transactions.csv", None, "1M") as f:
    for i in range(1, 1000001):
        f.write("%d|%d|%d|%.2f|%d|%s\n" % (
            i, 1 + i % 2000000, 1 + i % 500000, 10 + rng.random() * 2990,
            i % 3, dts(2023, 1, 1, rng.random() * 900)))

# ---- logs : 3M (id via AUTO_INCREMENT) --------------------------------
with w("logs.csv", None, "3M") as f:
    for i in range(1, 3000001):
        f.write("%d|%d|event message payload %d|%s\n" % (
            1 + i % 500000, i % 4, i, dts(2024, 1, 1, rng.random() * 600)))

print("[gen] done ->", OUT)
