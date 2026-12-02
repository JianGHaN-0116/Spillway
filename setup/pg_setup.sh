#!/bin/bash
# PostgreSQL tuning for the DASFAA 2027 experimental platform  (idempotent)
set -e
PGVER=16
PGCONF=/etc/postgresql/$PGVER/main/postgresql.conf
PGHBA=/etc/postgresql/$PGVER/main/pg_hba.conf

if grep -q "DASFAA 2027 experiment tuning" $PGCONF; then
  echo "postgresql.conf already tuned"
else
  cp -n $PGCONF ${PGCONF}.orig
  cat >> $PGCONF <<'EOF'

# ---- DASFAA 2027 experiment tuning ----
shared_buffers = 8GB
effective_cache_size = 40GB
work_mem = 64MB
maintenance_work_mem = 4GB
max_connections = 500
random_page_cost = 1.1
seq_page_cost = 1.0
effective_io_concurrency = 200
max_worker_processes = 40
max_parallel_workers = 32
max_parallel_workers_per_gather = 4
checkpoint_timeout = 30min
max_wal_size = 32GB
min_wal_size = 2GB
wal_buffers = 64MB
default_statistics_target = 500
track_io_timing = on
track_counts = on
log_min_duration_statement = 5000
log_line_prefix = '%t '
shared_preload_libraries = 'pg_stat_statements'
pg_stat_statements.max = 20000
pg_stat_statements.track = all
compute_query_id = on
jit = off
EOF
fi

# allow local passwordless access for the experiment harness
if ! grep -q "DASFAA local trust" $PGHBA; then
  cp -n $PGHBA ${PGHBA}.orig
  cat >> $PGHBA <<'EOF'
# ---- DASFAA local trust ----
local   all   all                     trust
host    all   all   127.0.0.1/32      trust
host    all   all   ::1/128           trust
EOF
fi

systemctl restart postgresql
sleep 4
systemctl is-active postgresql
pg_isready -h /var/run/postgresql -U postgres
echo "PG_TUNED"
