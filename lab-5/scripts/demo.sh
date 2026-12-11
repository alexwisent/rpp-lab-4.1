#!/usr/bin/env bash
# Демонстрация: операции касс для всех причин отказа (таблица 3 методички) и запросы к сервисам.
# Запуск (после docker compose up -d):  bash scripts/demo.sh
set -u
API=${API:-http://localhost:8000}
T="2026-11-10T14:32:05+07:00"

post() {   # $1 — JSON операции
  printf '%s -> ' "$(echo "$1" | grep -o '"operation_id": *"[^"]*"' | cut -d'"' -f4)"
  curl -s -o /dev/null -w '%{http_code}\n' -X POST "$API/operations" -H 'Content-Type: application/json' -d "$1"
}

echo "== Операции касс (ответ api — 202 или 422)"
post '{"operation_id":"S12-K03-000154","type":"purchase","customer_id":"C1042","store_id":"S12","check_number":"S12-000154","amount":"2490.00","occurred_at":"'$T'"}'
post '{"operation_id":"S12-K03-000155","type":"purchase","customer_id":"C1042","store_id":"S12","check_number":"S12-000155","amount":"1000.00","occurred_at":"'$T'"}'
post '{"operation_id":"S12-K03-000156","type":"redeem","customer_id":"C1042","store_id":"S12","check_number":"S12-000156","amount":"500.00","points":120,"occurred_at":"'$T'"}'
post '{"operation_id":"S12-K03-000157","type":"redeem","customer_id":"C1042","store_id":"S12","check_number":"S12-000157","amount":"500.00","points":151,"occurred_at":"'$T'"}'
post '{"operation_id":"S12-K03-000158","type":"redeem","customer_id":"C1042","store_id":"S12","check_number":"S12-000158","amount":"5000.00","points":1000,"occurred_at":"'$T'"}'
post '{"operation_id":"S12-K03-000159","type":"purchase","customer_id":"C1042","store_id":"S12","check_number":"S12-000154","amount":"100.00","occurred_at":"'$T'"}'
post '{"operation_id":"S07-K01-000010","type":"return","customer_id":"C2001","store_id":"S07","check_number":"S12-000154","occurred_at":"'$T'"}'
post '{"operation_id":"S12-K03-000160","type":"return","customer_id":"C1042","store_id":"S12","check_number":"S12-000154","occurred_at":"'$T'"}'
post '{"operation_id":"S12-K03-000161","type":"return","customer_id":"C1042","store_id":"S12","check_number":"S12-000154","occurred_at":"'$T'"}'
post '{"operation_id":"S12-K03-000162","type":"return","customer_id":"C1042","store_id":"S12","check_number":"S12-999999","occurred_at":"'$T'"}'
post '{"operation_id":"S07-K01-000011","type":"purchase","customer_id":"C2001","store_id":"S07","check_number":"S07-000011","amount":"780.50","occurred_at":"'$T'"}'
post '{"operation_id":"BAD-1","type":"gift","customer_id":"C1042","store_id":"S12","check_number":"X","occurred_at":"'$T'"}'

sleep 4   # обработка асинхронная: даём worker и подписчикам время
echo; echo "== GET /operations/S12-K03-000154";  curl -s "$API/operations/S12-K03-000154"; echo
echo; echo "== GET /accounts/C1042";             curl -s "$API/accounts/C1042" | python3 -m json.tool | head -40
echo; echo "== notifier: GET /notifications?customer_id=C1042"; curl -s "http://localhost:8001/notifications?customer_id=C1042"; echo
echo; echo "== notifier: GET /stats";            curl -s http://localhost:8001/stats; echo
echo; echo "== analytics: GET /stores";          curl -s http://localhost:8002/stores; echo
echo; echo "== analytics: GET /stats";           curl -s http://localhost:8002/stats; echo
