"""Сервис заказов кофейни (ЛР9): JSON-логи и метрики Prometheus.

Запуск: uvicorn main:app --host 0.0.0.0 --port 8000 --no-access-log

Переменные окружения:
  PAYMENT_DELAY      длительность имитации оплаты, секунд (0.2)
  PAYMENT_FAIL_RATE  доля отказов оплаты от 0 до 1 (0 — оплата всегда успешна);
                     нужна только для демонстрации графика «Доля ошибок»
"""
import asyncio
import json
import logging
import os
import random
import sys
import time
import uuid
from datetime import datetime, timezone
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from pydantic import BaseModel, Field

PAYMENT_DELAY = float(os.getenv("PAYMENT_DELAY", "0.2"))
PAYMENT_FAIL_RATE = float(os.getenv("PAYMENT_FAIL_RATE", "0"))

PRICES = {"espresso": 150, "cappuccino": 220, "tea": 120}
Drink = Literal["espresso", "cappuccino", "tea"]


# --- раздел III: структурное логирование -----------------------------------------


class JsonFormatter(logging.Formatter):
    """Одна запись — одна строка JSON с полями timestamp, level, event, order_id."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "event": record.getMessage(),
            "order_id": None,
        }
        extra_fields = getattr(record, "extra_fields", None)
        if isinstance(extra_fields, dict):
            payload.update(extra_fields)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def setup_logger(name: str = "app") -> logging.Logger:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    logger.handlers = [handler]
    logger.propagate = False  # иначе uvicorn напечатает запись второй раз текстом
    # Служебные сообщения uvicorn (запуск, ошибки) тоже выводим в JSON.
    for uvicorn_name in ("uvicorn", "uvicorn.error"):
        uv = logging.getLogger(uvicorn_name)
        uv.handlers = [handler]
        uv.propagate = False
    return logger


logger = setup_logger()


def log(level: int, event: str, **fields) -> None:
    logger.log(level, event, extra={"extra_fields": fields})


# --- раздел IV: метрики --------------------------------------------------------------

HTTP_REQUESTS_TOTAL = Counter(
    "http_requests_total", "Число обработанных HTTP-запросов", ["method", "path", "status"]
)
HTTP_REQUEST_DURATION = Histogram(
    "http_request_duration_seconds",
    "Длительность обработки HTTP-запроса, секунд",
    ["method", "path"],
    # корзины вокруг 200 мс оплаты, чтобы 95-й процентиль считался точнее
    buckets=(0.01, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.5, 1.0, 2.5, 5.0),
)
ORDERS_CREATED_TOTAL = Counter("orders_created_total", "Число созданных заказов", ["drink"])
ORDERS_IN_PROGRESS = Gauge("orders_in_progress", "Число заказов в статусе in_progress")

EXCLUDED_PATHS = {"/metrics", "/health"}


# --- раздел II: сервис заказов -------------------------------------------------------


class OrderIn(BaseModel):
    drink: Drink
    quantity: int = Field(ge=1, le=10)


class OrderOut(BaseModel):
    id: str
    drink: Drink
    quantity: int
    total: int
    status: Literal["in_progress", "completed"]


class PaymentFailed(Exception):
    pass


orders: dict[str, OrderOut] = {}  # заказы хранятся в памяти процесса

app = FastAPI(title="Кофейня (ЛР9)")


@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    if request.url.path in EXCLUDED_PATHS:
        return await call_next(request)
    start = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        duration = time.perf_counter() - start
        route = request.scope.get("route")
        # шаблон маршрута, а не адрес с идентификатором заказа
        path = route.path if route is not None else "unmatched"
        HTTP_REQUESTS_TOTAL.labels(request.method, path, str(status_code)).inc()
        HTTP_REQUEST_DURATION.labels(request.method, path).observe(duration)


async def pay(order_id: str, total: int) -> None:
    """Имитация оплаты: фиксированная задержка, по умолчанию всегда успешна."""
    await asyncio.sleep(PAYMENT_DELAY)
    if PAYMENT_FAIL_RATE and random.random() < PAYMENT_FAIL_RATE:
        raise PaymentFailed(f"Платёж по заказу {order_id} отклонён")


@app.post("/orders", status_code=201, response_model=OrderOut)
async def create_order(data: OrderIn) -> OrderOut:
    order_id = str(uuid.uuid4())  # идентификатор создаётся до начала оплаты
    total = PRICES[data.drink] * data.quantity
    log(logging.INFO, "payment_started", order_id=order_id, total=total)
    try:
        await pay(order_id, total)
    except PaymentFailed as exc:
        log(logging.ERROR, "payment_failed", order_id=order_id, total=total, reason=str(exc))
        raise HTTPException(status_code=502, detail="Оплата не прошла") from exc

    order = OrderOut(
        id=order_id, drink=data.drink, quantity=data.quantity, total=total, status="in_progress"
    )
    orders[order_id] = order
    ORDERS_CREATED_TOTAL.labels(data.drink).inc()
    ORDERS_IN_PROGRESS.inc()
    log(logging.INFO, "order_created", order_id=order_id, drink=data.drink,
        quantity=data.quantity, total=total)
    return order


@app.post("/orders/{order_id}/complete", response_model=OrderOut)
async def complete_order(order_id: str) -> OrderOut:
    order = orders.get(order_id)
    if order is None:
        log(logging.WARNING, "order_not_found", order_id=order_id)
        raise HTTPException(status_code=404, detail="Заказ не найден")
    if order.status == "completed":
        log(logging.WARNING, "order_already_completed", order_id=order_id)
        raise HTTPException(status_code=409, detail="Заказ уже выполнен")
    order.status = "completed"
    ORDERS_IN_PROGRESS.dec()
    log(logging.INFO, "order_completed", order_id=order_id, drink=order.drink, total=order.total)
    return order


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/metrics")
async def metrics() -> Response:
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
