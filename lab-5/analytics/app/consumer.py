"""Фоновое получение событий из очереди analytics.events (общий для FastAPI-подписчиков код)."""

import asyncio
import json
import logging
from typing import Awaitable, Callable

import aio_pika

from .topology import declare_queue

log = logging.getLogger("analytics")


async def consume_events(url: str, handler: Callable[[dict], Awaitable[None]],
                         ready: asyncio.Event | None = None) -> None:
    """Бесконечно читать события и подтверждать каждое после обработки."""
    connection = await aio_pika.connect_robust(url)
    async with connection:
        channel = await connection.channel()
        await channel.set_qos(prefetch_count=1)
        queue = await declare_queue(channel)
        if ready:
            ready.set()
        log.info("Подписка на очередь %s", queue.name)
        async with queue.iterator() as messages:
            async for message in messages:
                try:
                    event = json.loads(message.body.decode("utf-8"))
                    await handler(event)
                except Exception:
                    # Неверный формат или ошибка обработки: записать в журнал и отбросить,
                    # чтобы одно плохое событие не остановило получение остальных
                    log.exception("Событие %s отброшено", message.message_id)
                    await message.reject(requeue=False)
                    continue
                await message.ack()                      # после обработки


async def run_consumer(url: str, handler: Callable[[dict], Awaitable[None]],
                       ready: asyncio.Event | None = None) -> None:
    """Фоновая задача: при сбое (например, брокер ещё не готов) — запись в журнал и новая попытка."""
    while True:
        try:
            await consume_events(url, handler, ready)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Получение событий прервано, повтор через 5 с")
            await asyncio.sleep(5)
