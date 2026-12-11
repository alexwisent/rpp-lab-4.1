"""Микросервис worker (задачи 2.3 и 3.1).

Порядок для каждого сообщения из очереди operations:
  1) обработать операцию в одной транзакции и зафиксировать её;
  2) опубликовать событие в loyalty.events и дождаться подтверждения брокера;
  3) только после этого подтвердить (ack) исходное сообщение.
Запуск:  python -m app.main
"""

import asyncio
import json
import logging

import aio_pika
from sqlalchemy.ext.asyncio import create_async_engine

from . import config
from .db import metadata
from .domain import InvalidOperation
from .processing import process_operation
from .topology import declare_events, declare_operations

log = logging.getLogger("worker")


async def create_tables(engine) -> None:
    """Таблицы создаются автоматически при запуске worker."""
    async with engine.begin() as conn:
        await conn.run_sync(metadata.create_all)


async def publish_event(exchange: aio_pika.abc.AbstractExchange, event: dict) -> None:
    message = aio_pika.Message(
        body=json.dumps(event, ensure_ascii=False).encode("utf-8"),
        content_type="application/json",
        message_id=event["operation_id"],                  # номер операции
        delivery_mode=aio_pika.DeliveryMode.PERSISTENT,    # delivery_mode=2
    )
    # await завершается после подтверждения брокера (publisher confirms)
    await exchange.publish(message, routing_key="", mandatory=True)


async def handle(message: aio_pika.abc.AbstractIncomingMessage, engine, events_exchange) -> None:
    try:
        data = json.loads(message.body.decode("utf-8"))
        event = await process_operation(engine, data)     # транзакция уже зафиксирована
    except (json.JSONDecodeError, UnicodeDecodeError, InvalidOperation) as exc:
        # Повтор не поможет: сообщение отклоняется без возврата в очередь
        log.error("Сообщение %s отклонено: %s", message.message_id, exc)
        await message.reject(requeue=False)
        return
    except Exception:
        # Временная ошибка (например, база недоступна): вернуть сообщение в очередь
        log.exception("Ошибка обработки %s, сообщение вернётся в очередь", message.message_id)
        await asyncio.sleep(1)
        await message.nack(requeue=True)
        return

    try:
        await publish_event(events_exchange, event)
    except Exception:
        # Транзакция зафиксирована, а событие не опубликовано: сообщение вернётся,
        # worker найдёт операцию в базе и опубликует событие повторно без пересчёта
        log.exception("Событие %s не опубликовано", event["operation_id"])
        await asyncio.sleep(1)
        await message.nack(requeue=True)
        return

    await message.ack()                                    # ack — последним
    log.info("%s %s %s: %+d, баланс %d%s", event["operation_id"], event["type"], event["status"],
             event["points_delta"], event["balance_after"],
             f" ({event['reject_reason']})" if event["reject_reason"] else "")


async def main() -> None:
    logging.basicConfig(level=config.LOG_LEVEL, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    engine = create_async_engine(config.DATABASE_URL, pool_size=5)
    await create_tables(engine)

    connection = await aio_pika.connect_robust(config.RABBITMQ_URL)
    async with connection:
        channel = await connection.channel(publisher_confirms=True, on_return_raises=True)
        await channel.set_qos(prefetch_count=1)            # по одному сообщению
        _, queue = await declare_operations(channel)
        events_exchange = await declare_events(channel)    # до начала обработки
        log.info("worker запущен, ожидание операций")

        async with queue.iterator() as messages:
            async for message in messages:
                await handle(message, engine, events_exchange)
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
