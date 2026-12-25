# Лабораторная работа №9. Сбор телеметрии и панели мониторинга в Grafana

Сервис заказов кофейни на FastAPI. Логи выводятся в stdout в формате JSON, метрики
отдаются в формате Prometheus. Prometheus опрашивает сервис каждые 5 секунд,
Grafana показывает панель «Кофейня», а оповещение ServiceDown срабатывает при
недоступности сервиса.

```
app:8000 ──JSON-логи──> stdout (docker compose logs app)
   ▲
   │ GET /metrics каждые 5 с
prometheus:9090 ──PromQL──> grafana:3000 (панель «Кофейня»)
   └── alerts.yml: ServiceDown
```

## Структура

```
lab-9/
  app/main.py                     # сервис: заказы, JSON-логи, метрики, middleware
  app/Dockerfile, app/requirements.txt
  docker-compose.yml              # app (8000), prometheus v3.5.0 (9090), grafana 12.1.0 (3000)
  prometheus/prometheus.yml       # job app, цель app:8000, интервал 5 с
  prometheus/alerts.yml           # правило ServiceDown
  grafana/provisioning/datasources/datasource.yml   # источник Prometheus (uid: prometheus)
  grafana/provisioning/dashboards/dashboards.yml    # автозагрузка панели
  grafana/dashboard.json          # панель «Кофейня» (3 графика)
  scripts/load.sh                 # заказы и их выполнение
  tests/test_app.py
```

## Сервис (`app/main.py`)

| Эндпоинт | Ответ |
|---|---|
| `POST /orders` `{"drink": "cappuccino", "quantity": 2}` | 201 и поля `id`, `drink`, `quantity`, `total`, `status`. Неверные данные дают 422 |
| `POST /orders/{order_id}/complete` | 200 и статус `completed`. Нет заказа — 404, заказ уже выполнен — 409 |
| `GET /health` | `{"status": "ok"}` |
| `GET /metrics` | метрики в формате Prometheus |

Правила обработки заказа:

- Цены: espresso — 150, cappuccino — 220, tea — 120 руб.
- Количество — от 1 до 10.
- `total = цена × количество`.
- UUID заказа создаётся до оплаты. Оплата длится 200 мс и всегда успешна. После
  оплаты заказ получает статус `in_progress`.

Переменная `PAYMENT_FAIL_RATE` (по умолчанию `0`) включает отказы оплаты: событие
`payment_failed` с уровнем ERROR и ответ 502. Она нужна только для того, чтобы показать
на графике «Доля ошибок» ненулевое значение.

### Логи

Каждая строка — один JSON-объект с полями `timestamp`, `level`, `event`, `order_id`.
Служебные сообщения uvicorn тоже выводятся в JSON, у них `order_id` равен `null`.
Журнал доступа uvicorn отключён (`--no-access-log`).

| Событие | Уровень |
|---|---|
| `payment_started` | INFO |
| `order_created` | INFO |
| `order_completed` | INFO |
| `payment_failed` | ERROR |
| `order_not_found`, `order_already_completed` | WARNING |

Пример записей одного выполненного заказа (`docker compose logs app | grep <order_id>`):

```json
{"timestamp": "2026-12-25T09:26:02.325388+00:00", "level": "INFO", "event": "payment_started", "order_id": "612201f2-04f8-4c89-8637-72b478edd8e8", "total": 150}
{"timestamp": "2026-12-25T09:26:02.526194+00:00", "level": "INFO", "event": "order_created", "order_id": "612201f2-04f8-4c89-8637-72b478edd8e8", "drink": "espresso", "quantity": 1, "total": 150}
{"timestamp": "2026-12-25T09:26:04.826832+00:00", "level": "INFO", "event": "order_completed", "order_id": "612201f2-04f8-4c89-8637-72b478edd8e8", "drink": "espresso", "total": 150}
```

Между `payment_started` и `order_created` проходит 200 мс — это время оплаты.

### Метрики

| Метрика | Тип | Метки |
|---|---|---|
| `http_requests_total` | Counter | `method`, `path`, `status` |
| `http_request_duration_seconds` | Histogram | `method`, `path` |
| `orders_created_total` | Counter | `drink` |
| `orders_in_progress` | Gauge | — |

HTTP-метрики заполняет middleware для всех маршрутов, кроме `/metrics` и `/health`.
В метку `path` записывается шаблон маршрута (`/orders/{order_id}/complete`), а не адрес
с UUID, поэтому `order_id` в метки не попадает. Корзины гистограммы собраны вокруг 0,2 с,
чтобы 95-й процентиль считался точнее.

## Запуск

```bash
cd lab-9
docker compose up --build
```

В другом терминале:

```bash
cd lab-9
bash scripts/load.sh                       # 5 заказов, 3 из них выполнены (+ проверки 422/409/404)
docker compose logs app | grep <order_id>  # команду с нужным id скрипт печатает в конце
```

Что проверить:

- http://localhost:9090/targets — цель `app` в состоянии **UP**;
- http://localhost:3000 (admin / admin) → Dashboards → **Кофейня**.

Источник данных и панель подключаются автоматически через provisioning.

Без Docker:

```bash
cd lab-9/app
pip install -r requirements.txt
uvicorn main:app --port 8000 --no-access-log
```

## Панель «Кофейня»: запросы PromQL

| График | Единица | Запрос |
|---|---|---|
| Запросы в секунду | `reqps` | `sum by (path) (rate(http_requests_total[1m]))` |
| Доля ошибок | `percent` | `100 * (sum(increase(http_requests_total{status=~"5.."}[5m])) or vector(0)) / sum(increase(http_requests_total[5m]))` |
| Время ответа | `s` | `histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{method="POST", path="/orders"}[5m])))` |

Чтобы на графиках были данные, повторите `bash scripts/load.sh` несколько раз и выберите
диапазон времени «Last 15 minutes». `rate` и `increase` считают прирост между опросами,
поэтому запросы лучше растянуть во времени:

```bash
for i in $(seq 10); do bash scripts/load.sh > /dev/null; sleep 5; done
```

Ненулевая доля ошибок (раздел VI, по желанию):

```bash
PAYMENT_FAIL_RATE=0.3 docker compose up -d app
for i in $(seq 10); do bash scripts/load.sh > /dev/null; sleep 5; done
docker compose up -d app            # вернуть оплату без отказов
```

Если вы измените панель в Grafana, сохраните её JSON в `grafana/dashboard.json`:
Dashboard → Export → Export as JSON → **Export the dashboard to use it externally** выключить
→ Download file.

## Раздел VII. Оповещение ServiceDown

```bash
docker compose exec prometheus promtool check rules /etc/prometheus/alerts.yml
docker compose stop app      # через 5–10 с — Pending, через 30 с — Firing
docker compose start app     # после следующего опроса оповещение снимается
```

Состояние оповещения: http://localhost:9090/alerts.

## Тесты

```bash
cd lab-9
pip install -r app/requirements.txt httpx
python -m unittest -v
```

## Что проверено

- 8 тестов проходят: правила заказа, коды 201, 404, 409 и 422, метрики, JSON-логи,
  отказ оплаты.
- `promtool check config` и `promtool check rules` (Prometheus v3.5.0) не нашли ошибок.
- Prometheus v3.5.0 с этим же `prometheus.yml`, где цель заменена на `localhost:8000`,
  опрашивал сервис:
  - `up{job="app"}` = 1, все три запроса панели вернули данные: p95 `POST /orders`
    около 0,25 с, доля ошибок при `PAYMENT_FAIL_RATE=0.3` около 12 %;
  - после остановки сервиса ServiceDown перешёл в Pending, затем в Firing;
    после запуска оповещение снято.
- Docker-образы и Grafana здесь не запускались: в этой среде нет Docker. Файл
  `grafana/dashboard.json` написан вручную в формате Grafana (schemaVersion 41).
  Если Grafana не загрузит его, создайте панель по таблице запросов выше и
  экспортируйте её.
