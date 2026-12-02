#!/bin/bash
# Smoke test: proxy + two clients, ~45 s.
cd /root/dasfaa
pkill -f 'dbdefense.proxy' ; sleep 1
DASFAA_RUN_NAME=smoke1 ./venv/bin/python -m dbdefense.proxy --method none \
    --port 9100 --duration 55 --log-dir /root/dasfaa/results/raw \
    > /root/dasfaa/results/smoke_proxy.log 2>&1 &
PROXY=$!
./venv/bin/python -c "
import sys, time, socket
sys.path.insert(0,'/root/dasfaa')
from experiments.run_experiment import wait_for_port
wait_for_port(9100, timeout=90); print('port ready', flush=True)
"
./venv/bin/python traffic/client.py --port 9100 --mode oltp --qps 220 \
    --duration 35 --users 400 --conn 24 \
    --out /root/dasfaa/results/raw/smoke1.c0.jsonl
./venv/bin/python traffic/client.py --port 9100 --mode olap --qps 4 \
    --duration 35 --users 24 --conn 8 \
    --out /root/dasfaa/results/raw/smoke1.c1.jsonl
wait $PROXY
echo "=== proxy log ==="
cat /root/dasfaa/results/smoke_proxy.log
echo "=== metrics ==="
./venv/bin/python analysis/aggregate.py smoke1
