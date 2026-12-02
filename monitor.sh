#!/bin/bash
# 每 60s 快照一次实验进度到 results/progress.txt
LOG=/root/dasfaa/results/matrix.log
RAW=/root/dasfaa/results/raw
OUT=/root/dasfaa/results/progress.txt
MAX=330
for ((i=0;i<MAX;i++)); do
  if grep -q "ALL DONE" "$LOG" 2>/dev/null; then
    echo "$(date +%H:%M:%S) STATUS=FINISHED" >> "$OUT"
    break
  fi
  done_n=$(grep -c "done in" "$LOG" 2>/dev/null)
  runs=$((done_n/2))
  cur=$(ls -t $RAW/*.jsonl 2>/dev/null | head -1)
  cur=$(basename "$cur" 2>/dev/null | sed -E "s/\.c[0-9]+\.jsonl$//")
  load=$(cut -d" " -f1 /proc/loadavg)
  if pgrep -f "dbdefense.proxy" >/dev/null 2>&1; then alive=up; else alive=idle; fi
  echo "$(date +%H:%M:%S) runs=$runs lines=$done_n load=$load proxy=$alive cur=$cur" >> "$OUT"
  sleep 60
done
