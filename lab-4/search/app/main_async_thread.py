"""Версия 4.3 (дополнительное задание): как 4.2, но составление маршрутов
вынесено из цикла событий в рабочий поток через asyncio.to_thread.

Получение данных (база, поставщики) остаётся асинхронным и берётся из версии 4.2
без изменений. Чистая функция build_routes выполняется не в потоке цикла событий,
а в пуле потоков, поэтому цикл может обслуживать другие запросы (в том числе /health).
Параллельного ускорения вычислений нет: код на Python в потоках одного процесса
исполняется под одним GIL.
Запуск:  uvicorn app.main_async_thread:app --workers 1
"""

import asyncio
import time
from datetime import date

from fastapi import FastAPI, Request

from .common import unavailable, validate
from .config import MAX_ROUTES, SUPPLIERS
from .main_async import fetch_supplier, lifespan, load_own_flights   # как в 4.2
from .models import route_to_json
from .routing import build_routes

app = FastAPI(title="Поиск авиаперелётов — асинхронная версия + to_thread", lifespan=lifespan)


@app.get("/search")
async def search_flights(request: Request, origin: str, destination: str, date: date):
    validate(origin, destination)
    started = time.perf_counter()
    http, engine = request.app.state.http, request.app.state.engine

    # База и три поставщика — одновременно, как в 4.2
    results = await asyncio.gather(
        load_own_flights(engine, date),
        *(fetch_supplier(http, name, url, date) for name, url in SUPPLIERS),
        return_exceptions=True,
    )
    own, supplier_results = results[0], results[1:]
    if isinstance(own, BaseException):
        raise own

    all_flights, failed = list(own), []
    for (name, _), result in zip(SUPPLIERS, supplier_results):
        if isinstance(result, BaseException):
            failed.append(name)
        else:
            all_flights += result
    if len(failed) == len(SUPPLIERS) and not own:
        return unavailable()

    # единственное отличие от 4.2: маршруты считаются в рабочем потоке, цикл событий свободен
    routes = await asyncio.to_thread(build_routes, all_flights, origin, destination, date, MAX_ROUTES)
    return {
        "routes": [route_to_json(r) for r in routes],
        "failed_suppliers": failed,
        "processing_ms": round((time.perf_counter() - started) * 1000, 1),
    }


@app.get("/health")
async def health():
    return {"status": "ok"}
