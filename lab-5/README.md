# Лабораторная работа №5. Взаимодействие микросервисов через RabbitMQ

Бонусная программа сети магазинов: кассы передают операции (покупка, возврат,
оплата баллами), worker рассчитывает баллы, notifier и analytics получают события
об обработке через обменник fanout.

| Сервис | Порт | Что делает |
|---|---|---|
| `api` | 8000 | приём операций (`POST /operations`, 202/422/503), результаты и балансы |
| `worker` | — | очередь `operations` → расчёт баллов → PostgreSQL → событие в `loyalty.events` |
| `notifier` | 8001 | уведомления покупателям (`GET /notifications?customer_id=`, `GET /stats`) |
| `analytics` | 8002 | статистика магазинов (`GET /stores`, `GET /stores/{id}`, `GET /stats`) |
| `postgres` | — | `postgres:17` |
| `rabbitmq` | 15672 | `rabbitmq:4-management`, панель http://localhost:15672 (loyalty / loyalty) |

Топология брокера:

- `loyalty` (direct) → очередь `operations` (quorum), ключ `operation`;
- `loyalty.events` (fanout) → очереди `notifier.events` и `analytics.events` (quorum).

## Запуск

```bash
cd lab-5
docker compose up -d --build
docker compose ps                # postgres и rabbitmq — healthy, остальные — Up
bash scripts/demo.sh             # операции для всех случаев таблицы 3 и запросы к сервисам
```

Логины и пароли берутся из `.env` (образец — `.env.example`), по умолчанию `loyalty`.

Если в Codespaces контейнеры не видят друг друга (тайм-ауты подключения к `postgres`
или `rabbitmq`), выполните `sudo iptables-legacy -P FORWARD ACCEPT` и повторите `docker compose up -d`.

## Тесты

```bash
cd worker && python -m unittest        # доменный слой; с TEST_DATABASE_URL — и обработка с PostgreSQL
cd api && python -m unittest           # формат операции; с TEST_DATABASE_URL — маршруты
cd notifier && python -m unittest
cd analytics && python -m unittest
```
