#!/usr/bin/env bash
# Full experimental programme.  Run in the background; poll results/matrix.log
set -u
cd /root/dasfaa
LOG=/root/dasfaa/results/matrix.log
mkdir -p /root/dasfaa/results/raw /root/dasfaa/results/figures
echo "=== start $(date) ===" > $LOG

# clean previous test artefacts (keep the calibration outputs)
rm -f /root/dasfaa/results/raw/*__*.jsonl /root/dasfaa/results/raw/*__*.json \
      /root/dasfaa/results/raw/*__*.log /root/dasfaa/results/raw/smoke1* \
      2>/dev/null

agg () { ./venv/bin/python analysis/aggregate.py >> $LOG 2>&1; }

echo "--- phase: main $(date)" >> $LOG
./venv/bin/python experiments/run_matrix.py --phase main --duration 90 >> $LOG 2>&1
agg
echo "--- main done $(date)" >> $LOG

echo "--- phase: ablation $(date)" >> $LOG
./venv/bin/python experiments/run_matrix.py --phase ablation --duration 90 >> $LOG 2>&1
agg
echo "--- ablation done $(date)" >> $LOG

echo "--- phase: stress $(date)" >> $LOG
./venv/bin/python experiments/run_matrix.py --phase stress --duration 80 >> $LOG 2>&1
agg
echo "--- stress done $(date)" >> $LOG

echo "--- phase: sensitivity $(date)" >> $LOG
./venv/bin/python experiments/run_matrix.py --phase sensitivity --duration 80 >> $LOG 2>&1
agg
echo "--- sensitivity done $(date)" >> $LOG

echo "--- phase: overhead $(date)" >> $LOG
./venv/bin/python experiments/run_matrix.py --phase overhead --duration 60 >> $LOG 2>&1
agg
echo "--- overhead done $(date)" >> $LOG

echo "--- figures $(date)" >> $LOG
./venv/bin/python analysis/plot.py >> $LOG 2>&1
echo "=== ALL DONE $(date)" >> $LOG
