#!/usr/bin/env bash
# Запуск без Docker: три экземпляра на портах 5001–5003 и балансировщик на 8000.
#   bash scripts/run_local.sh          — счётчик в PostgreSQL (по умолчанию)
#   bash scripts/run_local.sh memory   — счётчик в памяти процесса (раздел II, IV.1)
#   bash scripts/run_local.sh stop     — остановить всё
#   bash scripts/run_local.sh stop 2   — остановить только service-2
#   bash scripts/run_local.sh start 2  — запустить только service-2 (счётчик: STORAGE, по умолчанию db)
# Журналы — в каталоге logs/.
set -u
cd "$(dirname "$0")/.."
mkdir -p logs

pid_of() {  # PID экземпляра по INSTANCE_ID из его окружения
  for p in $(pgrep -f "service/app.py"); do
    tr '\0' '\n' < "/proc/$p/environ" 2>/dev/null | grep -qx "INSTANCE_ID=service-$1" && echo "$p"
  done
}

start_one() {
  INSTANCE_ID="service-$1" PORT="500$1" COUNTER_STORAGE="$2" JOB_ENABLED="$3" \
    nohup python service/app.py >> "logs/service-$1.log" 2>&1 &
}

if [ "${1:-}" = "stop" ]; then
  if [ -n "${2:-}" ]; then kill $(pid_of "$2"); echo "service-$2 остановлен"; exit 0; fi
  pkill -f "service/app.py"; pkill -f "balancer/balancer.py"; exit 0
fi

export DATABASE_URL="${DATABASE_URL:-postgresql://lab7:lab7@localhost:5432/lab7}"

if [ "${1:-}" = "start" ]; then
  STORAGE="${STORAGE:-db}"; JOB=1; [ "$STORAGE" = "memory" ] && JOB=0
  start_one "$2" "$STORAGE" "$JOB"; echo "service-$2 запущен"; exit 0
fi

STORAGE="${1:-db}"
JOB_ENABLED=1
[ "$STORAGE" = "memory" ] && JOB_ENABLED=0
for i in 1 2 3; do start_one "$i" "$STORAGE" "$JOB_ENABLED"; done
pgrep -f "balancer/balancer.py" > /dev/null || \
  nohup python balancer/balancer.py > logs/balancer.log 2>&1 &
echo "Экземпляры запущены (счётчик: $STORAGE), балансировщик: http://localhost:8000"
