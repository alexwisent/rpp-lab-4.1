#!/usr/bin/env bash
# Раздел V.4 / VI.4: создать заказы и выполнить часть из них.
#   bash scripts/load.sh            — 5 заказов, 3 выполнены
#   ORDERS=20 COMPLETE=12 bash scripts/load.sh
set -eu
APP="${APP:-http://localhost:8000}"
ORDERS="${ORDERS:-5}"
COMPLETE="${COMPLETE:-3}"
DRINKS=(espresso cappuccino tea)

ids=()
for n in $(seq 1 "$ORDERS"); do
  drink="${DRINKS[$(( (n - 1) % 3 ))]}"
  qty=$(( (n - 1) % 4 + 1 ))
  resp=$(curl -s -X POST "$APP/orders" -H "Content-Type: application/json" \
    -d "{\"drink\": \"$drink\", \"quantity\": $qty}")
  echo "POST /orders -> $resp"
  id=$(echo "$resp" | sed -n 's/.*"id":"\([^"]*\)".*/\1/p')
  [ -n "$id" ] && ids+=("$id")
done

for id in "${ids[@]:0:$COMPLETE}"; do
  echo "POST /orders/$id/complete -> $(curl -s -X POST "$APP/orders/$id/complete")"
done

echo
echo "Неверный запрос (422): $(curl -s -o /dev/null -w '%{http_code}' -X POST "$APP/orders" \
  -H 'Content-Type: application/json' -d '{"drink": "latte", "quantity": 0}')"
echo "Повторное выполнение (409): $(curl -s -o /dev/null -w '%{http_code}' -X POST "$APP/orders/${ids[0]}/complete")"
echo "Несуществующий заказ (404): $(curl -s -o /dev/null -w '%{http_code}' -X POST "$APP/orders/00000000-0000-0000-0000-000000000000/complete")"
echo
echo "Записи журнала выполненного заказа:"
echo "  docker compose logs app | grep ${ids[0]}"
