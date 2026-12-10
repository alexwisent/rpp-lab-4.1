#!/usr/bin/env bash
# Профили py-spy под нагрузкой C=10 без Docker (задачи 3.6 и 4.1).
# Аргумент — модуль версии, например app.main_sync. Профиль записывается 60 с.
set -u
cd "$(dirname "$0")/.."
MOD=${1:-app.main_sync}; short=${MOD#app.}; RATE=${RATE:-50}
mkdir -p results /tmp/l4
pkill -9 -f "uvicorn app.main"; sleep 1
(cd search && exec uvicorn "$MOD:app" --port 8000 --workers 1 --log-level warning \
   > "/tmp/l4/search-$MOD.log" 2>&1 < /dev/null) &
until curl -sf localhost:8000/health >/dev/null; do sleep 0.3; done
PID=$(pgrep -f "uvicorn $MOD:app")

python load/load.py --mode closed -c 10 --duration 150 --warmup 5 --label "$MOD-profile" &
LOAD=$!; sleep 10
if [ "$MOD" = "app.main_sync" ]; then
  py-spy record --pid "$PID" --duration 60 --rate "$RATE" --nonblocking -o "results/flame_${short}.svg"
  py-spy record --pid "$PID" --duration 60 --rate "$RATE" --nonblocking --idle -o "results/flame_${short}_idle.svg"
fi
py-spy dump --pid "$PID" > "results/dump_${short}.txt" 2>&1
wait $LOAD
pkill -9 -f "uvicorn app.main"
