#!/usr/bin/env bash
# Замеры без Docker: заглушки и сервис запускаются как обычные процессы uvicorn.
# Перед запуском должны работать PostgreSQL и три заглушки (порты 8001–8003).
set -u
cd "$(dirname "$0")/.."
mkdir -p results /tmp/l4
OUT=${OUT:-results/measurements.jsonl}
DUR=${DUR:-60}; WARM=${WARM:-10}

start_search() {   # $1 — модуль версии
  pkill -9 -f "uvicorn app.main" ; pkill -9 -f "multiprocessing" ; sleep 1
  (cd search && exec uvicorn "$1:app" --port 8000 --workers 1 --log-level warning \
     > "/tmp/l4/search-$1.log" 2>&1 < /dev/null) &
  until curl -sf localhost:8000/health >/dev/null; do sleep 0.3; done
  PID=$(pgrep -f "uvicorn $1:app")
}

for MOD in ${VERSIONS:-app.main_sync app.main_async_naive app.main_async app.main_async_proc}; do
  start_search "$MOD"
  for C in 1 10 40 80; do
    python load/load.py --mode closed -c $C --duration $DUR --warmup $WARM --label "$MOD" --json $OUT
  done
  python load/load.py --mode open --rps 5 --duration $DUR --warmup $WARM --label "$MOD" --json $OUT

done
pkill -9 -f "uvicorn app.main"; pkill -9 -f "multiprocessing"
