"""Передача событий об изменении состояния заказа подписчикам.

Приложение работает в одном процессе, поэтому события передаются через
очереди asyncio.Queue в памяти: у каждого подписчика своя очередь.
"""
import asyncio
from collections import defaultdict
from dataclasses import dataclass

from app.db import OrderStatus


@dataclass(frozen=True)
class OrderStatusChanged:
    order_id: int
    status: OrderStatus


_queues: dict[int, set[asyncio.Queue]] = defaultdict(set)


def subscribe(order_id: int) -> asyncio.Queue:
    """Создаёт очередь, регистрирует её для заказа и возвращает."""
    queue: asyncio.Queue = asyncio.Queue()
    _queues[order_id].add(queue)
    return queue


def unsubscribe(order_id: int, queue: asyncio.Queue) -> None:
    queues = _queues.get(order_id)
    if queues is None:
        return
    queues.discard(queue)
    if not queues:
        del _queues[order_id]


def publish(event: OrderStatusChanged) -> None:
    """Помещает событие во все очереди, зарегистрированные для заказа."""
    for queue in list(_queues.get(event.order_id, ())):
        queue.put_nowait(event)


def subscriber_count(order_id: int) -> int:
    return len(_queues.get(order_id, ()))
