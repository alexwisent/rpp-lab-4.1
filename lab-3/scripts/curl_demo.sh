#!/usr/bin/env bash
# ЛР3, задача 4.3: проход путей процесса запросами curl.
# Запуск (приложение уже работает: docker compose up):  bash scripts/curl_demo.sh
# Нужен свежий запуск приложения: данные хранятся в памяти, номера выдач начинаются с 1.

BASE=${BASE:-http://localhost:8000}
J='-s -H Content-Type:application/json'
SHORT='{id, status, allowed_events, due_date, fine, last_event: .journal[-1].event}'

step() { echo; echo "=== $*"; }
run()  { echo "\$ $*"; eval "$*"; echo; }

day() { date -d "+$1 days" +%Y-%m-%dT%H:%M:%S; }   # время «через N дней»
T6=$(day 6); T12=$(day 12); T15=$(day 15); T45=$(day 45)

step "0. Приложение готово"
run "curl $J $BASE/health"

step "1. P1 — основной путь: бронь -> проверка -> выдача -> возврат без повреждений"
run "curl $J -X POST $BASE/loans -d '{\"reader_id\": 1, \"book_id\": 2}' | jq -c '$SHORT'"
run "curl $J -X POST $BASE/loans/1/check-debt | jq -c '$SHORT'"
run "curl $J -X POST $BASE/loans/1/issue | jq -c '$SHORT'"
run "curl $J -X POST $BASE/loans/1/return -d '{\"damaged\": false}' | jq -c '$SHORT'"
run "curl $J $BASE/loans/1"

step "2. P2 — выдача отклонена: задолженность (у читателя 2 неоплаченный штраф)"
run "curl $J -X POST $BASE/loans -d '{\"reader_id\": 2, \"book_id\": 2}' | jq -c '$SHORT'"
run "curl $J -X POST $BASE/loans/2/check-debt | jq -c '{id, status, allowed_events, journal: [.journal[].event], reason: .journal[-1].reason}'"

step "3. P6 и P7 — цикл продления, затем P5 — возврат с повреждением"
run "curl $J -X POST $BASE/loans -d '{\"reader_id\": 4, \"book_id\": 3}' | jq -c '$SHORT'"
run "curl $J -X POST $BASE/loans/3/check-debt | jq -c '$SHORT'"
run "curl $J -X POST $BASE/loans/3/issue | jq -c '$SHORT'"
run "curl $J -X POST $BASE/loans/3/extend | jq -c '$SHORT'"
run "curl $J -X POST $BASE/loans/3/extend | jq -c '{status, due_date, last_event: .journal[-1]}'"
run "curl $J -X POST $BASE/loans/3/return -d '{\"damaged\": true}' | jq -c '{status, fine, journal: [.journal[].event]}'"
run "curl $J $BASE/readers/4"

step "4. Недопустимые события (409) в разных состояниях"
run "curl $J -X POST $BASE/loans/2/issue -w '  -> HTTP %{http_code}\n'"
run "curl $J -X POST $BASE/loans/1/extend -w '  -> HTTP %{http_code}\n'"
run "curl $J -X POST $BASE/loans -d '{\"reader_id\": 3, \"book_id\": 1}' | jq -c '$SHORT'"
run "curl $J -X POST $BASE/loans/4/return -d '{\"damaged\": false}' -w '  -> HTTP %{http_code}\n'"
run "curl $J $BASE/loans/4 | jq -c '$SHORT'"

step "5. Некорректные данные (422) и несуществующая сущность (404)"
run "curl $J -X POST $BASE/loans -d '{\"reader_id\": \"abc\", \"book_id\": 2}' -w '  -> HTTP %{http_code}\n'"
run "curl $J -X POST $BASE/loans/4/issue -w '  -> HTTP %{http_code}\n'"
run "curl $J $BASE/loans/999 -w '  -> HTTP %{http_code}\n'"

step "6. Таймеры. Подготовка: очередь на книгу 1, ещё одна бронь и одна выдача"
run "curl $J -X POST $BASE/books/1/queue -d '{\"reader_id\": 4}'"
run "curl $J -X POST $BASE/loans -d '{\"reader_id\": 1, \"book_id\": 3}' | jq -c '$SHORT'"
run "curl $J -X POST $BASE/loans -d '{\"reader_id\": 3, \"book_id\": 2}' | jq -c '$SHORT'"
run "curl $J -X POST $BASE/loans/6/check-debt | jq -c '{status}'"
run "curl $J -X POST $BASE/loans/6/issue | jq -c '$SHORT'"

step "7. P4 и P3 — через 6 дней брони сняты: книга 1 ушла следующему, книга 3 — в фонд"
run "curl $J -X POST $BASE/internal/tick -d '{\"now\": \"$T6\"}'"
run "curl $J $BASE/loans/4 | jq -c '{status, journal: [.journal[] | {event}]}'"
run "curl $J $BASE/loans/7 | jq -c '$SHORT'"
run "curl $J $BASE/loans/5 | jq -c '{status, last_event: .journal[-1].event}'"

step "8. P8 — через 12 дней: напоминание (непрерывающий таймер, состояние не меняется)"
run "curl $J -X POST $BASE/internal/tick -d '{\"now\": \"$T12\"}'"
run "curl $J $BASE/loans/6 | jq -c '$SHORT'"

step "9. P9 — через 15 дней: срок истёк, выдача просрочена"
run "curl $J -X POST $BASE/internal/tick -d '{\"now\": \"$T15\"}'"
run "curl $J $BASE/loans/6 | jq -c '$SHORT'"

step "10. P10 — через 45 дней (срок + 30): билет заблокирован, дело передано администрации"
run "curl $J -X POST $BASE/internal/tick -d '{\"now\": \"$T45\"}'"
run "curl $J $BASE/loans/6"
run "curl $J $BASE/readers/3"

step "11. Перевод часов назад (422)"
run "curl $J -X POST $BASE/internal/tick -d '{\"now\": \"2020-01-01T00:00:00\"}' -w '  -> HTTP %{http_code}\n'"
