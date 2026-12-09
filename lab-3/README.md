# Лабораторная работа №3. Реализация жизненного цикла бизнес-сущности

Предметные области: **1 — выдача книг в библиотеке** (реализована в коде),
**2 — бронирование переговорной комнаты** (вариант 3, только проектирование: схема и модель состояний).

## Что где

| Папка / файл | Содержимое |
|---|---|
| `library/domain/` | доменный слой: агрегаты, объекты-значения, **классы состояний** (`states.py`), доменные события |
| `library/application/` | `LendingProcess` (методы по задачам BPMN), **функции шлюзов** (`gateways.py`), порты `Clock` и `Administration` |
| `library/adapters/` | репозитории в памяти, часы приложения, веб-адаптер Flask |
| `docs/` | BPMN-схемы (`*.bpmn` открываются в bpmn.io / Camunda Modeler, `*.png`), диаграммы состояний |
| `tests/` | 22 теста (`python -m unittest -v`) |
| `scripts/curl_demo.sh` | проход всех путей процесса запросами curl |

## Запуск

```bash
cd lab-3
docker compose up --build -d     # приложение на http://localhost:8000
docker compose ps                # статус должен быть (healthy)
bash scripts/curl_demo.sh        # сценарии curl (нужен свежий запуск приложения)
docker compose down
```

Без Docker: `pip install -r requirements.txt && gunicorn -c gunicorn.conf.py wsgi:app`.

Если в Codespaces `curl localhost:8000` не отвечает, добавьте в сервис `library`
файла `docker-compose.yml` строку `network_mode: host` и уберите блок `ports`.

## Основные маршруты

`POST /loans` → `POST /loans/<id>/check-debt` → `POST /loans/<id>/issue` →
(`POST /loans/<id>/extend`) → `POST /loans/<id>/return {"damaged": false}`;
`GET /loans/<id>` — состояние, допустимые события и журнал; `POST /internal/tick {"now": "..."}` — перевод часов.
