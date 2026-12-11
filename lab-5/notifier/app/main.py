"""Микросервис notifier (задача 3.2): уведомления по событиям из notifier.events.

GET /notifications?customer_id=…  — уведомления покупателя (пустой массив, если нет)
GET /stats                        — получено событий и отправлено уведомлений
GET /health                       — подписка на очередь работает
"""

import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from . import config
from .consumer import run_consumer
from .service import Notifier

logging.basicConfig(level="INFO", format="%(asctime)s %(name)s %(levelname)s %(message)s")
notifier = Notifier(config.UNSUBSCRIBED, config.MIN_DELAY_MS, config.MAX_DELAY_MS)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Получение событий — фоновая задача: HTTP-маршруты при этом работают
    app.state.ready = asyncio.Event()
    task = asyncio.create_task(run_consumer(config.RABBITMQ_URL, notifier.handle, app.state.ready))
    yield
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


app = FastAPI(title="Бонусная программа — notifier", lifespan=lifespan)


@app.get("/notifications")
async def notifications(customer_id: str):
    return notifier.for_customer(customer_id)


@app.get("/stats")
async def stats():
    return notifier.stats()


@app.get("/health")
async def health():
    ok = app.state.ready.is_set()
    return JSONResponse(status_code=200 if ok else 503, content={"status": "ok" if ok else "starting"})
