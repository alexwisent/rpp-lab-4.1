# Лабораторная работа №4. Асинхронная модель исполнения компонента

Агрегатор поиска авиаперелётов: сервис поиска (FastAPI), собственная база рейсов
(PostgreSQL) и три заглушки поставщиков. Сервис реализован в трёх версиях:

| Модуль | Задача | Описание |
|---|---|---|
| `app.main_sync` | 3.3 | обработчики `def`, requests по очереди, `time.sleep`, SQLAlchemy + psycopg |
| `app.main_async_naive` | 4.1 | те же функции, но обработчики `async def` (блокируют цикл событий) |
| `app.main_async` | 4.2 | httpx.AsyncClient + asyncpg, `asyncio.gather`, `asyncio.timeout`, `asyncio.sleep` |
| `app.main_async_proc` | 4.3 | как 4.2, но вычисления (разбор JSON, маршруты, сериализация) — в `ProcessPoolExecutor` |

## Запуск в Docker

```bash
cd lab-4
docker compose up -d --build                              # синхронная версия
docker compose ps                                         # все сервисы (healthy)
curl "localhost:8000/search?origin=SVO&destination=VVO&date=2027-01-10"

APP_MODULE=app.main_async_naive docker compose up -d      # версия 4.1
APP_MODULE=app.main_async docker compose up -d            # версия 4.2
APP_MODULE=app.main_async_proc docker compose up -d       # версия 4.3 (CPU_WORKERS — число процессов, по умолчанию 2)
```

База заполняется при запуске сервиса поиска (`python -m app.seed`): 1500 рейсов
в сутки на 120 дней с 01.01.2027, генератор `random.Random(42)`.

## Нагрузка и профиль

```bash
pip install httpx
python load/load.py --mode closed -c 10          # замкнутый режим, C клиентов
python load/load.py --mode open --rps 5          # открытый режим, 5 запросов в секунду

# окно 1 — профиль за 60 с (во время нагрузки в окне 2)
docker compose exec -u root search py-spy record -o /tmp/profile.svg --pid 1 --duration 60
docker compose exec -u root search py-spy record -o /tmp/profile_idle.svg --pid 1 --duration 60 --idle
docker compose cp search:/tmp/profile.svg ./profile.svg
docker compose cp search:/tmp/profile_idle.svg ./profile_idle.svg
docker compose exec -u root search py-spy dump --pid 1
```

## Без Docker

`scripts/measure_local.sh` и `scripts/profile_local.sh` запускают замеры и профили,
когда PostgreSQL и три заглушки (порты 8001–8003) работают как обычные процессы.
Результаты замеров — в `results/measurements.jsonl`, профили — `results/*.svg`.

## Тесты

```bash
cd search && python -m unittest
```
