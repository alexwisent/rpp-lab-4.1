"""Обменник loyalty.events и очередь notifier.events — с теми же параметрами, что в worker.

Объявление при запуске делает микросервис независимым от порядка запуска.
"""

import aio_pika

EVENTS_EXCHANGE = "loyalty.events"
QUEUE = "notifier.events"
QUORUM = {"x-queue-type": "quorum"}


async def declare_queue(channel: aio_pika.abc.AbstractChannel):
    exchange = await channel.declare_exchange(EVENTS_EXCHANGE, aio_pika.ExchangeType.FANOUT, durable=True)
    queue = await channel.declare_queue(QUEUE, durable=True, arguments=QUORUM)
    await queue.bind(exchange)
    return queue
