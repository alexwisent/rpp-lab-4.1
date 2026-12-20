"""Бизнес-операции с заказами.

Каждая операция проверяет правила предметной области (раздел I и таблица 3)
и сообщает о нарушениях собственными исключениями. Модуль не зависит от strawberry.
"""
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select

from app import db, events
from app.db import Order, OrderItem, OrderStatus

MIN_ITEMS, MAX_ITEMS = 1, 10
MIN_QUANTITY, MAX_QUANTITY = 1, 20
MIN_REASON, MAX_REASON = 3, 200


class NotFound(Exception):
    """Сущность не найдена."""


class TransitionNotAllowed(Exception):
    """Событие недопустимо в текущем состоянии заказа."""


class OrderValidationError(Exception):
    """Нарушено правило оформления заказа или причина отмены неверной длины."""


@dataclass(frozen=True)
class ItemInput:
    dish_id: int
    quantity: int


# Таблица 3: событие -> (допустимые исходные состояния, новое состояние)
TRANSITIONS: dict[str, tuple[frozenset[OrderStatus], OrderStatus]] = {
    "accept": (frozenset({OrderStatus.CREATED}), OrderStatus.ACCEPTED),
    "mark_ready": (frozenset({OrderStatus.ACCEPTED}), OrderStatus.READY),
    "mark_delivered": (frozenset({OrderStatus.READY}), OrderStatus.DELIVERED),
    "cancel": (
        frozenset({OrderStatus.CREATED, OrderStatus.ACCEPTED}),
        OrderStatus.CANCELLED,
    ),
}


def _validate_text(value: str, field: str, max_len: int) -> str:
    value = (value or "").strip()
    if not value:
        raise OrderValidationError(f"Поле {field} не может быть пустым")
    if len(value) > max_len:
        raise OrderValidationError(f"Поле {field} длиннее {max_len} символов")
    return value


async def create_order(
    restaurant_id: int,
    customer_name: str,
    delivery_address: str,
    items: list[ItemInput],
) -> Order:
    customer_name = _validate_text(customer_name, "customerName", 200)
    delivery_address = _validate_text(delivery_address, "deliveryAddress", 300)

    if not MIN_ITEMS <= len(items) <= MAX_ITEMS:
        raise OrderValidationError(
            f"В заказе должно быть от {MIN_ITEMS} до {MAX_ITEMS} позиций, передано {len(items)}"
        )
    dish_ids = [item.dish_id for item in items]
    if len(set(dish_ids)) != len(dish_ids):
        raise OrderValidationError("Одно блюдо может входить в заказ только одной позицией")
    for item in items:
        if not MIN_QUANTITY <= item.quantity <= MAX_QUANTITY:
            raise OrderValidationError(
                f"Количество блюда {item.dish_id} должно быть от {MIN_QUANTITY} "
                f"до {MAX_QUANTITY}, передано {item.quantity}"
            )

    async with db.Session() as session, session.begin():
        if await session.get(db.Restaurant, restaurant_id) is None:
            raise NotFound(f"Ресторан {restaurant_id} не найден")

        dishes = {
            dish.id: dish
            for dish in await session.scalars(
                select(db.Dish).where(db.Dish.id.in_(dish_ids))
            )
        }
        missing = [dish_id for dish_id in dish_ids if dish_id not in dishes]
        if missing:
            raise NotFound(f"Блюдо {missing[0]} не найдено")
        foreign = [d for d in dish_ids if dishes[d].restaurant_id != restaurant_id]
        if foreign:
            raise OrderValidationError(
                f"Блюдо {foreign[0]} не принадлежит ресторану {restaurant_id}"
            )

        # Цена фиксируется в позиции; сумма заказа — сумма стоимости позиций.
        total = sum(
            (dishes[item.dish_id].price * item.quantity for item in items), Decimal("0")
        )
        order = Order(
            restaurant_id=restaurant_id,
            customer_name=customer_name,
            delivery_address=delivery_address,
            status=OrderStatus.CREATED,
            total=total,
        )
        session.add(order)
        await session.flush()  # получить идентификатор заказа
        session.add_all(
            OrderItem(
                order_id=order.id,
                dish_id=item.dish_id,
                quantity=item.quantity,
                price=dishes[item.dish_id].price,
            )
            for item in items
        )
    return order


async def _apply(order_id: int, event: str, cancel_reason: str | None = None) -> Order:
    allowed_from, new_status = TRANSITIONS[event]
    async with db.Session() as session, session.begin():
        # Блокировка строки: параллельные события по одному заказу выполняются по очереди.
        order = await session.get(Order, order_id, with_for_update=True)
        if order is None:
            raise NotFound(f"Заказ {order_id} не найден")
        if order.status not in allowed_from:
            raise TransitionNotAllowed(
                f"Событие {event} недопустимо в состоянии {order.status.value}"
            )
        order.status = new_status
        if cancel_reason is not None:
            order.cancel_reason = cancel_reason
    # Событие передаётся только после сохранения изменения.
    events.publish(events.OrderStatusChanged(order.id, order.status))
    return order


async def accept(order_id: int) -> Order:
    return await _apply(order_id, "accept")


async def mark_ready(order_id: int) -> Order:
    return await _apply(order_id, "mark_ready")


async def mark_delivered(order_id: int) -> Order:
    return await _apply(order_id, "mark_delivered")


async def cancel(order_id: int, reason: str) -> Order:
    reason = (reason or "").strip()
    if not MIN_REASON <= len(reason) <= MAX_REASON:
        raise OrderValidationError(
            f"Причина отмены должна содержать от {MIN_REASON} до {MAX_REASON} символов"
        )
    return await _apply(order_id, "cancel", cancel_reason=reason)
