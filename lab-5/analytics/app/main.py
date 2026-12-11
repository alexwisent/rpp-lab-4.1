"""Микросервис analytics (задача 3.3): статистика магазинов по событиям из analytics.events.

GET /stores             — статистика по всем магазинам (пустой список, если событий не было)
GET /stores/{store_id}  — статистика магазина, 404 для магазина без событий
GET /stats              — число полученных событий
GET /health             — подписка на очередь работает
"""

import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

from . import config
from .consumer import run_consumer
from .stats import Analytics

logging.basicConfig(level="INFO", format="%(asctime)s %(name)s %(levelname)s %(message)s")
analytics = Analytics()


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.ready = asyncio.Event()
    task = asyncio.create_task(run_consumer(config.RABBITMQ_URL, analytics.handle, app.state.ready))
    yield
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


app = FastAPI(title="Бонусная программа — analytics", lifespan=lifespan)


@app.get("/stores")
async def stores():
    return analytics.all_stores()


@app.get("/stores/{store_id}")
async def store(store_id: str):
    data = analytics.store(store_id)
    if data is None:
        raise HTTPException(404, "По магазину ещё нет событий")
    return data


@app.get("/stats")
async def stats():
    return {"events_received": analytics.received}


@app.get("/health")
async def health():
    ok = app.state.ready.is_set()
    return JSONResponse(status_code=200 if ok else 503, content={"status": "ok" if ok else "starting"})
