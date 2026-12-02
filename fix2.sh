#!/usr/bin/env bash
set -u
cd /root/dasfaa
LOG=/root/dasfaa/results/fix2.log
echo "=== FIX2 start $(date) ===" > $LOG

echo "--- overhead (offered 150 q/s) $(date)" >> $LOG
./venv/bin/python experiments/run_matrix.py --phase overhead --duration 60 >> $LOG 2>&1
./venv/bin/python analysis/aggregate.py >> $LOG 2>&1
echo "--- overhead done $(date)" >> $LOG

echo "--- repeats (seeds 2,3) $(date)" >> $LOG
./venv/bin/python experiments/run_matrix.py --phase repeats --duration 90 >> $LOG 2>&1
./venv/bin/python analysis/aggregate.py >> $LOG 2>&1
echo "--- repeats done $(date)" >> $LOG

echo "--- tables $(date)" >> $LOG
./venv/bin/python analysis/make_tables.py >> $LOG 2>&1
echo "=== FIX2 DONE $(date) ===" >> $LOG
