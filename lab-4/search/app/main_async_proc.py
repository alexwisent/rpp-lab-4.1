"""Версия 4.3 (дополнительное задание): полностью асинхронная, вычисления вынесены из процесса.

Ожидание — как в 4.2: httpx.AsyncClient, asyncpg, asyncio.gather, asyncio.timeout.
Отличие: процессорная работа (разбор JSON поставщиков, создание объектов рейсов,
составление маршрутов, сериализация ответа) выполняется в пуле процессов
ProcessPoolExecutor через loop.run_in_executor. У каждого рабочего процесса свой
интерпретатор и свой GIL, поэтому вычисления не останавливают цикл событий
и могут идти на других ядрах параллельно.
Запуск:  uvicorn app.main_async_proc:app --workers 1
"""

import asyncio
import json
import multiprocessing
import os
import time
from concurrent.futures import ProcessPoolExecutor
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from . import compute
from .common import unavailable, validate
from .config import DATABASE_URL_ASYNC, RETRY_PAUSE_S, SUPPLIER_BUDGET_S, SUPPLIERS
from .schema import flights

CPU_WORKERS = int(os.getenv("CPU_WORKERS", "2"))     # число процессов для вычислений


@asynccontextmanager
async def lifespan(app: FastAPI):
    limits = httpx.Limits(max_connections=200, max_keepalive_connections=100)
    app.state.http = httpx.AsyncClient(limits=limits, timeout=None)
    app.state.engine = create_async_engine(DATABASE_URL_ASYNC, pool_size=10, max_overflow=10)
    # spawn — новые чистые процессы, без копии цикла событий родителя
    app.state.pool = ProcessPoolExecutor(max_workers=CPU_WORKERS,
                                         mp_context=multiprocessing.get_context("spawn"))
    loop = asyncio.get_running_loop()
    await asyncio.gather(*(loop.run_in_executor(app.state.pool, compute.warm_up)
                           for _ in range(CPU_WORKERS)))      # процессы стартуют заранее
    yield
    await app.state.http.aclose()
    await app.state.engine.dispose()
    app.state.pool.shutdown()


app = FastAPI(title="Поиск авиаперелётов — асинхронная версия с пулом процессов", lifespan=lifespan)


async def load_own_rows(engine: AsyncEngine, day: date) -> list[tuple]:
    """Строки собственной базы за дату — кортежами, чтобы дёшево передать в процесс."""
    start = datetime.combine(day, datetime.min.time())
    query = select(flights.c.carrier, flights.c.flight_number, flights.c.origin,
                   flights.c.destination, flights.c.departure_time, flights.c.arrival_time,
                   flights.c.price).where(flights.c.departure_time >= start,
                                          flights.c.departure_time < start + timedelta(days=1))
    async with engine.connect() as conn:
        rows = (await conn.execute(query)).all()
    return [tuple(r) for r in rows]


async def fetch_supplier_body(http: httpx.AsyncClient, url: str, day: date) -> bytes:
    """Как в 4.2, но возвращает тело ответа без разбора: JSON разбирает рабочий процесс."""
    async with asyncio.timeout(SUPPLIER_BUDGET_S):
        try:
            r = await http.get(f"{url}/flights", params={"date": day.isoformat()})
            r.raise_for_status()
        except httpx.HTTPError:
            await asyncio.sleep(RETRY_PAUSE_S)
            r = await http.get(f"{url}/flights", params={"date": day.isoformat()})
            r.raise_for_status()
        return r.content


@app.get("/search")
async def search_flights(request: Request, origin: str, destination: str, date: date):
    validate(origin, destination)
    started = time.perf_counter()
    state = request.app.state

    # 1) ожидание — в цикле событий, одновременно (как в 4.2)
    results = await asyncio.gather(
        load_own_rows(state.engine, date),
        *(fetch_supplier_body(state.http, url, date) for _, url in SUPPLIERS),
        return_exceptions=True,
    )
    own, supplier_results = results[0], results[1:]
    if isinstance(own, BaseException):
        raise own
    bodies, failed = [], []
    for (name, _), result in zip(SUPPLIERS, supplier_results):
        if isinstance(result, BaseException):
            failed.append(name)
        else:
            bodies.append((name, result))
    if len(failed) == len(SUPPLIERS) and not own:
        return unavailable()

    # 2) вычисления — в отдельном процессе; цикл событий в это время свободен
    loop = asyncio.get_running_loop()
    routes = await loop.run_in_executor(state.pool, compute.routes_json,
                                        own, bodies, origin, destination, date.isoformat())

    # 3) ответ собирается из готовых байтов, без повторной сериализации в цикле событий
    tail = json.dumps({"failed_suppliers": failed,
                       "processing_ms": round((time.perf_counter() - started) * 1000, 1)})
    body = b'{"routes":' + routes + b"," + tail[1:].encode("utf-8")
    return Response(content=body, media_type="application/json")


@app.get("/health")
async def health():
    return {"status": "ok"}
