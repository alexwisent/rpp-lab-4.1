"""Асинхронная версия сервиса поиска (задача 4.2).

- httpx.AsyncClient и асинхронный движок SQLAlchemy (asyncpg) создаются
  один раз при запуске в lifespan и закрываются при остановке;
- три поставщика и собственная база опрашиваются ОДНОВРЕМЕННО через asyncio.gather;
- на каждого поставщика — asyncio.timeout(2 с), повтор после ошибки ВНУТРИ того же срока;
- пауза перед повтором — asyncio.sleep, цикл событий не останавливается;
- ошибка одного поставщика не прерывает опрос остальных (return_exceptions=True).
Запуск:  uvicorn app.main_async:app --workers 1
"""

import asyncio
import time
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta

import httpx
from fastapi import FastAPI, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from .common import unavailable, validate
from .config import (DATABASE_URL_ASYNC, MAX_ROUTES, RETRY_PAUSE_S,
                     SUPPLIER_BUDGET_S, SUPPLIERS)
from .models import Flight, flight_from_json, route_to_json
from .routing import build_routes
from .schema import flights


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Один клиент и один пул соединений на всё приложение
    limits = httpx.Limits(max_connections=200, max_keepalive_connections=100)
    app.state.http = httpx.AsyncClient(limits=limits, timeout=None)
    app.state.engine = create_async_engine(DATABASE_URL_ASYNC, pool_size=10, max_overflow=10)
    yield
    await app.state.http.aclose()
    await app.state.engine.dispose()


app = FastAPI(title="Поиск авиаперелётов — асинхронная версия", lifespan=lifespan)


async def load_own_flights(engine: AsyncEngine, day: date) -> list[Flight]:
    start = datetime.combine(day, datetime.min.time())
    query = select(flights).where(flights.c.departure_time >= start,
                                  flights.c.departure_time < start + timedelta(days=1))
    async with engine.connect() as conn:
        rows = (await conn.execute(query)).all()       # ожидание базы не блокирует цикл
    return [Flight(r.carrier, r.flight_number, r.origin, r.destination,
                   r.departure_time, r.arrival_time, r.price, "own") for r in rows]


async def fetch_supplier(http: httpx.AsyncClient, name: str, url: str, day: date) -> list[Flight]:
    """Срок 2 с охватывает обе попытки и паузу между ними."""
    async with asyncio.timeout(SUPPLIER_BUDGET_S):     # по истечении — TimeoutError
        try:
            r = await http.get(f"{url}/flights", params={"date": day.isoformat()})
            r.raise_for_status()
        except httpx.HTTPError:
            await asyncio.sleep(RETRY_PAUSE_S)         # пауза 200 мс, цикл событий свободен
            r = await http.get(f"{url}/flights", params={"date": day.isoformat()})
            r.raise_for_status()                       # вторая ошибка уходит наружу
        return [flight_from_json(item, name) for item in r.json()]


@app.get("/search")
async def search_flights(request: Request, origin: str, destination: str, date: date):
    validate(origin, destination)
    started = time.perf_counter()
    http, engine = request.app.state.http, request.app.state.engine

    # База и три поставщика — одновременно; исключения возвращаются как результаты
    results = await asyncio.gather(
        load_own_flights(engine, date),
        *(fetch_supplier(http, name, url, date) for name, url in SUPPLIERS),
        return_exceptions=True,
    )
    own, supplier_results = results[0], results[1:]
    if isinstance(own, BaseException):
        raise own                                      # отказ собственной базы — ошибка 500

    all_flights, failed = list(own), []
    for (name, _), result in zip(SUPPLIERS, supplier_results):
        if isinstance(result, BaseException):          # тайм-аут или две ошибки подряд
            failed.append(name)
        else:
            all_flights += result
    if len(failed) == len(SUPPLIERS) and not own:
        return unavailable()

    routes = build_routes(all_flights, origin, destination, date, MAX_ROUTES)
    return {
        "routes": [route_to_json(r) for r in routes],
        "failed_suppliers": failed,
        "processing_ms": round((time.perf_counter() - started) * 1000, 1),
    }


@app.get("/health")
async def health():
    return {"status": "ok"}
