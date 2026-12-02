#!/bin/bash
# Create the experimental database and load TPC-H SF1 + the OLTP dataset.
set -e
cd /root/dasfaa
CSV=/root/dasfaa/data/csv
PSQL="psql -h /var/run/postgresql -U postgres -v ON_ERROR_STOP=1 -q"

echo "[load] creating database dasfaa"
$PSQL -d postgres -c "DROP DATABASE IF EXISTS dasfaa;" >/dev/null
$PSQL -d postgres -c "CREATE DATABASE dasfaa;" >/dev/null

echo "[load] creating schema"
$PSQL -d dasfaa -f setup/schema.sql

for t in region nation part supplier partsupp customer orders lineitem; do
  echo "[load] COPY tpch.$t"
  $PSQL -d dasfaa -c "\copy tpch.$t FROM '$CSV/$t.csv' WITH (FORMAT csv, DELIMITER '|', NULL '')"
done

echo "[load] generating OLTP dataset"
$PSQL -d dasfaa -f setup/oltp_data.sql

echo "[load] building indexes + ANALYZE"
$PSQL -d dasfaa -f setup/index.sql

echo "[load] done"
$PSQL -d dasfaa -c "
SELECT schemaname, relname, n_live_tup AS rows
FROM pg_stat_user_tables ORDER BY n_live_tup DESC;"
$PSQL -d dasfaa -c "SELECT pg_size_pretty(pg_database_size('dasfaa'));"
