# Лабораторная работа №7. Масштабирование ПО

Три экземпляра Flask-сервиса за балансировщиком нагрузки (Round Robin, проверка `/health`
каждые 5 секунд). Счётчик посещений хранится в PostgreSQL. Периодическую задачу выполняет
только один экземпляр: для этого используется рекомендательная блокировка
`pg_try_advisory_xact_lock`.

```
                       ┌─> service-1 ─┐
клиент ─> balancer:8000 ┼─> service-2 ─┼─> PostgreSQL (counters, job_runs)
                       └─> service-3 ─┘
```

## Структура

```
lab-7/
  service/app.py            # экземпляр сервиса: /health, /process, /visits, фоновая задача
  balancer/balancer.py      # балансировщик: Round Robin, health check, /instances
  service/Dockerfile, balancer/Dockerfile
  docker-compose.yml        # postgres + service1..3 + balancer (наружу только порт 8000)
  docker-compose.local.yml  # только PostgreSQL с портом 5432 — для запуска без Docker-образов
  scripts/run_local.sh      # запуск трёх экземпляров и балансировщика без Docker
  scripts/checks.sh         # проверки разделов III–V
  tests/test_lab7.py
```

### Сервис (`service/app.py`)

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `INSTANCE_ID` | `service-1` | идентификатор экземпляра |
| `PORT` | `5001` | порт |
| `COUNTER_STORAGE` | `db` | `memory` — счётчик в переменной процесса, `db` — в таблице `counters` |
| `DATABASE_URL` | `postgresql://lab7:lab7@localhost:5432/lab7` | подключение к PostgreSQL |
| `JOB_ENABLED` | `1` | запускать периодическую задачу |
| `JOB_INTERVAL` | `10` | период задачи, секунд |
| `JOB_LOCK_KEY` | `7001` | ключ рекомендательной блокировки (одинаковый у всех экземпляров) |

| Эндпоинт | Ответ |
|---|---|
| `GET /health` | `{"status": "ok", "instance_id": "service-1"}` |
| `GET /process` | `{"instance_id": "service-1"}` |
| `POST /visits` | увеличивает счётчик на 1: `{"visits": 7, "instance_id": ...}` |
| `GET /visits` | `{"visits": 30, "instance_id": ..., "storage": "db"}` |

Счётчик в БД увеличивается одним запросом
`UPDATE counters SET value = value + 1 WHERE name = 'visits'`.

Фоновая задача запускается в начале каждого 10-секундного интервала и выполняет
в одной транзакции:

1. `SELECT pg_try_advisory_xact_lock(7001)`. Если блокировка не получена, в журнал
   пишется сообщение о пропуске, и транзакция завершается.
2. Проверяет, есть ли в `job_runs` запись для текущего слота:
   `slot = int(time.time()) // 10 * 10`.
3. Если записи нет, выполняет задачу и добавляет запись `(slot, instance_id, started_at)`.
   Поле `slot` уникальное.

Блокировка снимается автоматически при `COMMIT`.

### Балансировщик (`balancer/balancer.py`)

| Маршрут | Назначение |
|---|---|
| `GET /instances` | список экземпляров и их состояние (доступен / недоступен) |
| `POST /instances` | добавить экземпляр: JSON или форма с полями `host`, `port` |
| `DELETE /instances/<host>:<port>` | удалить экземпляр из пула |
| всё остальное | перенаправляется на активный экземпляр по Round Robin (`i = n mod k`) |

Фоновый поток (`daemon=True`) каждые 5 секунд отправляет `GET /health` каждому
экземпляру с таймаутом 1 секунда. Ответ 200 означает «доступен», любой другой ответ
или `requests.RequestException` — «недоступен». В ответе прокси есть заголовок
`X-Upstream` с адресом экземпляра. Если активных экземпляров нет, балансировщик
отвечает 503. Пул задаётся переменной `INSTANCES` (`host:port` через запятую).

## Разделы I–V без Docker-образов

```bash
cd lab-7
docker compose -f docker-compose.local.yml up -d       # раздел I: PostgreSQL
python -m venv .venv && . .venv/bin/activate
pip install -r service/requirements.txt -r balancer/requirements.txt
```

**Раздел II–III.** Счётчик в памяти, Round Robin, отказ экземпляра:

```bash
bash scripts/run_local.sh memory
bash scripts/checks.sh rr
bash scripts/run_local.sh stop 2                     # остановить экземпляр на 5002
sleep 6 && bash scripts/checks.sh rr                 # запросы идут на 5001 и 5003
STORAGE=memory bash scripts/run_local.sh start 2
sleep 6 && curl -s localhost:8000/instances          # 5002 снова доступен
```

**Раздел IV.1.** 30 запросов `POST /visits` и 3 запроса `GET /visits`:

```bash
bash scripts/checks.sh visits
```

**Раздел IV.2–IV.4.** Счётчик в таблице `counters`:

```bash
bash scripts/run_local.sh stop && bash scripts/run_local.sh
bash scripts/checks.sh reset && bash scripts/checks.sh visits    # все отвечают 30
bash scripts/run_local.sh stop && bash scripts/run_local.sh      # перезапуск
sleep 3 && for i in 1 2 3; do curl -s localhost:8000/visits; echo; done   # по-прежнему 30
```

**Раздел V.** Подождать 2 минуты и посмотреть `job_runs`. Затем остановить экземпляр,
который выполнил последний запуск, и убедиться, что задачу подхватил другой:

```bash
sleep 120 && bash scripts/checks.sh jobs
grep -h "пропущен" logs/service-*.log | tail
bash scripts/run_local.sh stop 2      # номер экземпляра из последней строки job_runs
sleep 25 && bash scripts/checks.sh jobs
```

Скрипты рассчитаны на Linux, macOS и WSL. На Windows без WSL проще выполнять работу
в Docker (раздел VI).

## Раздел VI. Docker

```bash
cd lab-7
docker compose up -d --build
docker compose ps                         # postgres — healthy, наружу опубликован только 8000
```

Повтор проверок:

```bash
export PSQL="docker compose exec -T postgres psql -U lab7 -d lab7"
bash scripts/checks.sh rr
docker compose stop service2 && sleep 6 && bash scripts/checks.sh rr
docker compose start service2 && sleep 6 && curl -s localhost:8000/instances
bash scripts/checks.sh reset && bash scripts/checks.sh visits
docker compose restart service1 service2 service3 && sleep 5 && bash scripts/checks.sh visits
sleep 120 && bash scripts/checks.sh jobs
docker compose logs service1 service2 service3 | grep "пропущен"
docker compose stop service3              # экземпляр, выполнивший последний запуск
sleep 25 && bash scripts/checks.sh jobs
```

После `restart` и повторного `visits` счётчик будет равен 60: 30 сохранились,
и прибавились 30 новых. Чтобы показать только сохранение, достаточно трёх `GET /visits`.

Счётчик в памяти в Docker:

```bash
COUNTER_STORAGE=memory docker compose up -d
```

## Результаты локальной проверки

9 запросов `GET /process`: `service-1, service-2, service-3` по кругу три раза.
После остановки `service-2` запросы чередуются между `service-3` и `service-1`. Через
следующую проверку после запуска `service-2` он возвращается в пул. Журнал балансировщика:

```
05:21:26 WARNING Экземпляр localhost:5002 исключён из активного пула
05:21:36 WARNING Экземпляр localhost:5002 возвращён в активный пул
```

| Хранение счётчика | Ответы 3 × `GET /visits` после 30 × `POST /visits` |
|---|---|
| в памяти процесса | `service-2: 10`, `service-3: 10`, `service-1: 10` |
| в таблице `counters` | `service-2: 30`, `service-3: 30`, `service-1: 30` |
| в `counters` после перезапуска всех экземпляров | `30`, `30`, `30` |

`job_runs`: одна запись на каждый интервал. Повторяющихся слотов нет:
`SELECT slot, count(*) FROM job_runs GROUP BY slot HAVING count(*) > 1` возвращает 0 строк.
Последний запуск выполнил `service-2`. После его остановки следующие запуски выполняли
`service-3` и `service-1`.

## Тесты

```bash
cd lab-7
python -m unittest -v
TEST_DATABASE_URL=postgresql://lab7:lab7@localhost:5432/lab7 python -m unittest -v
```
