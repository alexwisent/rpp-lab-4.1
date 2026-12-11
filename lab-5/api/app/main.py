"""Микросервис api (задачи 2.1–2.2): приём операций касс и выдача результатов.

POST /operations              — проверить формат, опубликовать в RabbitMQ, ответить 202
GET  /operations/{id}         — результат обработки (в формате события)
GET  /accounts/{customer_id}  — баланс и 20 последних операций
GET  /health                  — доступность базы данных и брокера
"""

import asyncio
import json
import logging
from contextlib import asynccontextmanager

import aio_pika
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import create_async_engine

from . import config
from .db import accounts, operations
from .schemas import OperationIn
from .topology import OPERATIONS_KEY, declare_operations

log = logging.getLogger("api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Одно соединение с брокером и один пул соединений с базой на всё приложение
    app.state.engine = create_async_engine(config.DATABASE_URL, pool_size=5)
    app.state.amqp = await aio_pika.connect_robust(config.RABBITMQ_URL)
    channel = await app.state.amqp.channel(publisher_confirms=True, on_return_raises=True)
    app.state.channel = channel
    app.state.exchange = await declare_operations(channel)
    yield
    await app.state.amqp.close()
    await app.state.engine.dispose()


app = FastAPI(title="Бонусная программа — api", lifespan=lifespan)


def operation_to_event(row) -> dict:
    """Строка operations -> формат события раздела III."""
    return {
        "operation_id": row.operation_id,
        "type": row.type,
        "customer_id": row.customer_id,
        "store_id": row.store_id,
        "status": row.status,
        "points_delta": row.points_delta,
        "balance_after": row.balance_after,
        "reject_reason": row.reject_reason,
        "processed_at": row.processed_at.isoformat(),
    }


@app.post("/operations", status_code=202)
async def accept_operation(op: OperationIn, request: Request):
    payload = op.to_message()
    message = aio_pika.Message(
        body=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        content_type="application/json",
        message_id=op.operation_id,                       # номер операции
        delivery_mode=aio_pika.DeliveryMode.PERSISTENT,   # delivery_mode=2
    )
    try:
        # await ждёт подтверждения брокера (publisher confirms)
        await request.app.state.exchange.publish(
            message, routing_key=OPERATIONS_KEY, mandatory=True, timeout=config.PUBLISH_TIMEOUT_S)
    except Exception as exc:                              # nack, возврат, обрыв, тайм-аут
        log.error("Операция %s не опубликована: %r", op.operation_id, exc)
        raise HTTPException(503, "Брокер не подтвердил приём операции, повторите позже")
    return {"operation_id": op.operation_id}


@app.get("/operations/{operation_id}")
async def get_operation(operation_id: str, request: Request):
    async with request.app.state.engine.connect() as conn:
        row = (await conn.execute(
            select(operations).where(operations.c.operation_id == operation_id))).first()
    if row is None:
        raise HTTPException(404, "Операция ещё не обработана")
    return operation_to_event(row)


@app.get("/accounts/{customer_id}")
async def get_account(customer_id: str, request: Request):
    async with request.app.state.engine.connect() as conn:
        balance = (await conn.execute(
            select(accounts.c.balance).where(accounts.c.customer_id == customer_id))).scalar_one_or_none()
        if balance is None:
            raise HTTPException(404, "Счёт не найден")
        rows = (await conn.execute(
            select(operations).where(operations.c.customer_id == customer_id)
            .order_by(operations.c.processed_at.desc()).limit(20))).all()
    return {"customer_id": customer_id, "balance": balance,
            "operations": [operation_to_event(r) for r in rows]}


@app.get("/health")
async def health(request: Request):
    state = {"database": "ok", "broker": "ok"}
    try:
        async with request.app.state.engine.connect() as conn:
            await asyncio.wait_for(conn.execute(text("SELECT 1")), timeout=2)
    except Exception:
        state["database"] = "unavailable"
    if request.app.state.amqp.is_closed or request.app.state.channel.is_closed:
        state["broker"] = "unavailable"
    ok = all(v == "ok" for v in state.values())
    return JSONResponse(status_code=200 if ok else 503, content={"status": "ok" if ok else "unavailable", **state})
