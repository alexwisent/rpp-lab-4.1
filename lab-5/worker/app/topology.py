"""Обменники и очереди RabbitMQ (задачи 2.2 и 3.1).

Параметры должны совпадать во всех сервисах, которые объявляют эти объекты,
иначе брокер закроет канал с ошибкой PRECONDITION_FAILED.
"""

import aio_pika

OPERATIONS_EXCHANGE = "loyalty"            # direct: операции касс
OPERATIONS_QUEUE = "operations"
OPERATIONS_KEY = "operation"

EVENTS_EXCHANGE = "loyalty.events"         # fanout: «операция обработана»
EVENT_QUEUES = ("notifier.events", "analytics.events")

QUORUM = {"x-queue-type": "quorum"}


async def declare_operations(channel: aio_pika.abc.AbstractChannel):
    """Обменник loyalty, кворумная очередь operations и привязка с ключом operation."""
    exchange = await channel.declare_exchange(OPERATIONS_EXCHANGE, aio_pika.ExchangeType.DIRECT, durable=True)
    queue = await channel.declare_queue(OPERATIONS_QUEUE, durable=True, arguments=QUORUM)
    await queue.bind(exchange, routing_key=OPERATIONS_KEY)
    return exchange, queue


async def declare_events(channel: aio_pika.abc.AbstractChannel):
    """Обменник loyalty.events и очереди подписчиков — до начала обработки,
    чтобы события не терялись, даже если notifier и analytics ещё не запущены."""
    exchange = await channel.declare_exchange(EVENTS_EXCHANGE, aio_pika.ExchangeType.FANOUT, durable=True)
    for name in EVENT_QUEUES:
        queue = await channel.declare_queue(name, durable=True, arguments=QUORUM)
        await queue.bind(exchange)          # fanout: ключ маршрутизации не нужен
    return exchange
