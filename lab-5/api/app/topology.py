"""Обменник и очередь операций (задача 2.2) — те же параметры, что в worker."""

import aio_pika

OPERATIONS_EXCHANGE = "loyalty"
OPERATIONS_QUEUE = "operations"
OPERATIONS_KEY = "operation"
QUORUM = {"x-queue-type": "quorum"}


async def declare_operations(channel: aio_pika.abc.AbstractChannel):
    exchange = await channel.declare_exchange(OPERATIONS_EXCHANGE, aio_pika.ExchangeType.DIRECT, durable=True)
    queue = await channel.declare_queue(OPERATIONS_QUEUE, durable=True, arguments=QUORUM)
    await queue.bind(exchange, routing_key=OPERATIONS_KEY)
    return exchange
