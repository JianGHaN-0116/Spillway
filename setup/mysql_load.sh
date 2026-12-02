#!/bin/bash
# Load TPC-H SF1 + the OLTP dataset into MySQL 8 (engine portability study).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
CSV="$ROOT/data/csv"
MYCSV="$ROOT/data/csv_mysql"
MY="mysql --local-infile=1 -u ${DASFAA_MYSQL_USER:-dasfaa} -h ${DASFAA_MYSQL_HOST:-127.0.0.1} -P ${DASFAA_MYSQL_PORT:-3306} ${DASFAA_MYSQL_DATABASE:-}"
# Prefer an option file or MYSQL_PWD over putting a password in process arguments.
export MYSQL_PWD="${DASFAA_MYSQL_PASSWORD:-}"

echo "[load] creating schema"
$MY < setup/mysql_schema.sql

load_tpch () {
  tbl=$1; cols=$2
  echo "[load] LOAD DATA tpch.$tbl"
  $MY -e "LOAD DATA LOCAL INFILE '$CSV/$tbl.csv' INTO TABLE tpch.$tbl \
    CHARACTER SET utf8mb4 FIELDS TERMINATED BY '|' OPTIONALLY ENCLOSED BY '\"' \
    LINES TERMINATED BY '\n' ($cols);"
}

load_tpch region   "r_regionkey, r_name, r_comment"
load_tpch nation   "n_nationkey, n_name, n_regionkey, n_comment"
load_tpch part     "p_partkey, p_name, p_mfgr, p_brand, p_type, p_size, p_container, p_retailprice, p_comment"
load_tpch supplier "s_suppkey, s_name, s_address, s_nationkey, s_phone, s_acctbal, s_comment"
load_tpch partsupp "ps_partkey, ps_suppkey, ps_availqty, ps_supplycost, ps_comment"
load_tpch customer "c_custkey, c_name, c_address, c_nationkey, c_phone, c_acctbal, c_mktsegment, c_comment"
load_tpch orders   "o_orderkey, o_custkey, o_orderstatus, o_totalprice, o_orderdate, o_orderpriority, o_clerk, o_shippriority, o_comment"
load_tpch lineitem "l_orderkey, l_partkey, l_suppkey, l_linenumber, l_quantity, l_extendedprice, l_discount, l_tax, l_returnflag, l_linestatus, l_shipdate, l_commitdate, l_receiptdate, l_shipinstruct, l_shipmode, l_comment"

load_oltp () {
  tbl=$1; cols=$2
  echo "[load] LOAD DATA oltp.$tbl"
  $MY -e "LOAD DATA LOCAL INFILE '$MYCSV/$tbl.csv' INTO TABLE oltp.$tbl \
    CHARACTER SET utf8mb4 FIELDS TERMINATED BY '|' OPTIONALLY ENCLOSED BY '\"' \
    LINES TERMINATED BY '\n' ($cols);"
}

load_oltp categories   "id, name"
load_oltp users        "id, name, email, region, status, balance, created_at"
load_oltp customers    "id, name, mktsegment, nation, acctbal, created_at"
load_oltp products     "id, name, category_id, price, stock, updated_at"
load_oltp orders       "id, user_id, customer_id, status, amount, created_at"
load_oltp order_items  "id, order_id, product_id, qty, price"
load_oltp transactions "id, order_id, user_id, amount, ttype, created_at"
load_oltp logs         "user_id, level, message, created_at"

echo "[load] building indexes + statistics"
$MY < setup/mysql_index.sql

echo "[load] row counts"
$MY -e "SELECT 'tpch.lineitem', COUNT(*) FROM tpch.lineitem
        UNION ALL SELECT 'tpch.orders', COUNT(*) FROM tpch.orders
        UNION ALL SELECT 'oltp.users', COUNT(*) FROM oltp.users
        UNION ALL SELECT 'oltp.orders', COUNT(*) FROM oltp.orders
        UNION ALL SELECT 'oltp.order_items', COUNT(*) FROM oltp.order_items
        UNION ALL SELECT 'oltp.logs', COUNT(*) FROM oltp.logs;"
echo "[load] done"
