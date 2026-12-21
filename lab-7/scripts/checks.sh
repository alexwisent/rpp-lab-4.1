#!/usr/bin/env bash
# Проверки разделов III–V через балансировщик.
#   bash scripts/checks.sh rr       — 9 запросов GET /process (Round Robin)
#   bash scripts/checks.sh visits   — 30 POST /visits, затем 3 GET /visits
#   bash scripts/checks.sh reset    — обнулить счётчик в таблице counters
#   bash scripts/checks.sh jobs     — записи job_runs и проверка «одна запись на интервал»
# PSQL — команда psql (по умолчанию к локальной базе; для Docker:
#   PSQL="docker compose exec -T postgres psql -U lab7 -d lab7" bash scripts/checks.sh jobs)
set -eu
LB="${LB:-http://localhost:8000}"
PSQL="${PSQL:-psql postgresql://lab7:lab7@localhost:5432/lab7}"

case "${1:-}" in
  rr)
    for n in $(seq 0 8); do echo "запрос $n: $(curl -s "$LB/process")"; done
    curl -s "$LB/instances"; echo ;;
  visits)
    for _ in $(seq 30); do curl -s -X POST "$LB/visits" > /dev/null; done
    for _ in 1 2 3; do curl -s "$LB/visits"; done ;;
  reset)
    $PSQL -c "UPDATE counters SET value = 0 WHERE name = 'visits'" ;;
  jobs)
    $PSQL -c "SELECT slot, instance_id, started_at FROM job_runs ORDER BY slot"
    $PSQL -c "SELECT count(*) AS intervals, count(DISTINCT slot) AS distinct_slots FROM job_runs" ;;
  *)
    echo "Использование: $0 rr|visits|reset|jobs"; exit 1 ;;
esac
