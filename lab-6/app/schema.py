"""Схема и обработчики GraphQL.

Обработчики запросов получают данные только через функции модуля db,
обработчики мутаций только вызывают функции модуля services. SQL здесь не выполняется.
"""
import logging
import os
from collections.abc import AsyncGenerator, Awaitable, Callable
from datetime import datetime
from decimal import Decimal
from typing import Any, TypeVar

import strawberry
from graphql import GraphQLError
from strawberry.dataloader import DataLoader
from strawberry.types import Info

from app import db, events, services

log = logging.getLogger(__name__)

T = TypeVar("T")

OrderStatus = strawberry.enum(db.OrderStatus, description="Состояние заказа")


# --- типы схемы (таблица 4) -------------------------------------------------------


@strawberry.type
class Restaurant:
    id: strawberry.ID
    name: str
    address: str

    @strawberry.field
    async def dishes(self) -> list["Dish"]:
        return [to_dish(row) for row in await db.list_dishes(int(self.id))]


@strawberry.type
class Dish:
    id: strawberry.ID
    name: str
    price: Decimal
    restaurant_id: strawberry.Private[int]

    @strawberry.field
    async def restaurant(self, info: Info) -> Restaurant:
        return to_restaurant(await info.context["restaurants"].load(self.restaurant_id))


@strawberry.type
class OrderItem:
    quantity: int
    price: Decimal
    dish_id: strawberry.Private[int]

    @strawberry.field(description="Стоимость позиции: цена за порцию × количество")
    def amount(self) -> Decimal:
        return self.price * self.quantity

    @strawberry.field
    async def dish(self, info: Info) -> Dish:
        return to_dish(await info.context["dishes"].load(self.dish_id))


@strawberry.type
class Order:
    id: strawberry.ID
    status: OrderStatus
    total: Decimal
    created_at: datetime
    customer_name: str
    delivery_address: str
    cancel_reason: str | None
    restaurant_id: strawberry.Private[int]

    @strawberry.field
    async def restaurant(self, info: Info) -> Restaurant:
        return to_restaurant(await info.context["restaurants"].load(self.restaurant_id))

    @strawberry.field
    async def items(self, info: Info) -> list[OrderItem]:
        rows = await info.context["items"].load(int(self.id))
        return [to_item(row) for row in rows]


def to_restaurant(row: db.Restaurant) -> Restaurant:
    return Restaurant(id=strawberry.ID(str(row.id)), name=row.name, address=row.address)


def to_dish(row: db.Dish) -> Dish:
    return Dish(
        id=strawberry.ID(str(row.id)),
        name=row.name,
        price=row.price,
        restaurant_id=row.restaurant_id,
    )


def to_item(row: db.OrderItem) -> OrderItem:
    return OrderItem(quantity=row.quantity, price=row.price, dish_id=row.dish_id)


def to_order(row: db.Order) -> Order:
    return Order(
        id=strawberry.ID(str(row.id)),
        status=row.status,
        total=row.total,
        created_at=row.created_at,
        customer_name=row.customer_name,
        delivery_address=row.delivery_address,
        cancel_reason=row.cancel_reason,
        restaurant_id=row.restaurant_id,
    )


# --- загрузчики (задача 4.2) ------------------------------------------------------


async def load_restaurants(ids: list[int]) -> list[db.Restaurant | None]:
    found = await db.get_restaurants(ids)
    return [found.get(i) for i in ids]


async def load_dishes(ids: list[int]) -> list[db.Dish | None]:
    found = await db.get_dishes(ids)
    return [found.get(i) for i in ids]


async def load_items(order_ids: list[int]) -> list[list[db.OrderItem]]:
    found = await db.get_items_by_orders(order_ids)
    return [found.get(i, []) for i in order_ids]


class DirectLoader:
    """Вариант без пакетной загрузки (задача 4.1): каждый load — отдельный SQL-запрос.

    Интерфейс совпадает с DataLoader, поэтому обработчики полей не меняются.
    """

    def __init__(self, fetch: Callable[[int], Awaitable[Any]]):
        self._fetch = fetch

    async def load(self, key: int) -> Any:
        return await self._fetch(key)


# DATALOADERS=0 включает вариант задачи 4.1 — для заполнения таблицы 6.
USE_DATALOADERS = os.getenv("DATALOADERS", "1") not in ("0", "false", "False", "")


def make_loaders(use_dataloaders: bool = USE_DATALOADERS) -> dict[str, Any]:
    if use_dataloaders:
        return {
            "restaurants": DataLoader(load_fn=load_restaurants),
            "dishes": DataLoader(load_fn=load_dishes),
            "items": DataLoader(load_fn=load_items),
        }
    return {
        "restaurants": DirectLoader(db.get_restaurant),
        "dishes": DirectLoader(db.get_dish),
        "items": DirectLoader(db.get_items),
    }


async def get_context() -> dict[str, Any]:
    # Вызывается для каждого GraphQL-запроса: у каждого запроса свои загрузчики и кэш.
    return make_loaders()


# --- исключения services -> ошибки GraphQL (таблица 5) ----------------------------

ERROR_CODES: dict[type[Exception], str] = {
    services.NotFound: "NOT_FOUND",
    services.TransitionNotAllowed: "TRANSITION_NOT_ALLOWED",
    services.OrderValidationError: "VALIDATION_ERROR",
}


async def call(operation: Awaitable[T]) -> T:
    try:
        return await operation
    except tuple(ERROR_CODES) as exc:
        raise GraphQLError(str(exc), extensions={"code": ERROR_CODES[type(exc)]}) from exc
    except Exception as exc:
        log.exception("Ошибка при выполнении операции")
        raise GraphQLError("Internal error", extensions={"code": "INTERNAL_ERROR"}) from exc


def parse_id(value: strawberry.ID) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def require_id(value: strawberry.ID, entity: str) -> int:
    parsed = parse_id(value)
    if parsed is None:
        raise GraphQLError(f"{entity} {value} не найден", extensions={"code": "NOT_FOUND"})
    return parsed


# --- запросы и мутации ------------------------------------------------------------


@strawberry.input
class CreateOrderItemInput:
    dish_id: strawberry.ID
    quantity: int


@strawberry.input
class CreateOrderInput:
    restaurant_id: strawberry.ID
    customer_name: str
    delivery_address: str
    items: list[CreateOrderItemInput]


@strawberry.type
class Query:
    @strawberry.field(description="Заказ по идентификатору; null, если не найден")
    async def order(self, id: strawberry.ID) -> Order | None:
        order_id = parse_id(id)
        row = await db.get_order(order_id) if order_id is not None else None
        return to_order(row) if row else None

    @strawberry.field(description="Заказы в состоянии status (или все), новые первыми")
    async def orders(self, status: OrderStatus | None = None) -> list[Order]:
        return [to_order(row) for row in await db.list_orders(status)]

    @strawberry.field
    async def restaurants(self) -> list[Restaurant]:
        return [to_restaurant(row) for row in await db.list_restaurants()]


@strawberry.type
class Mutation:
    @strawberry.mutation
    async def create_order(self, input: CreateOrderInput) -> Order | None:
        items = [
            services.ItemInput(dish_id=require_id(i.dish_id, "Блюдо"), quantity=i.quantity)
            for i in input.items
        ]
        row = await call(
            services.create_order(
                restaurant_id=require_id(input.restaurant_id, "Ресторан"),
                customer_name=input.customer_name,
                delivery_address=input.delivery_address,
                items=items,
            )
        )
        return to_order(row)

    @strawberry.mutation
    async def accept_order(self, id: strawberry.ID) -> Order | None:
        return to_order(await call(services.accept(require_id(id, "Заказ"))))

    @strawberry.mutation
    async def mark_order_ready(self, id: strawberry.ID) -> Order | None:
        return to_order(await call(services.mark_ready(require_id(id, "Заказ"))))

    @strawberry.mutation
    async def mark_order_delivered(self, id: strawberry.ID) -> Order | None:
        return to_order(await call(services.mark_delivered(require_id(id, "Заказ"))))

    @strawberry.mutation
    async def cancel_order(self, id: strawberry.ID, reason: str) -> Order | None:
        return to_order(await call(services.cancel(require_id(id, "Заказ"), reason)))


# --- подписка (задача 5.1) --------------------------------------------------------


@strawberry.type
class Subscription:
    @strawberry.subscription
    async def order_status_changed(
        self, order_id: strawberry.ID
    ) -> AsyncGenerator[Order, None]:
        oid = require_id(order_id, "Заказ")
        # Очередь регистрируется до чтения текущего состояния, иначе событие,
        # случившееся между чтением и регистрацией, было бы потеряно.
        queue = events.subscribe(oid)
        try:
            row = await db.get_order(oid)
            if row is None:
                raise GraphQLError(f"Заказ {oid} не найден", extensions={"code": "NOT_FOUND"})
            yield to_order(row)  # текущее состояние
            status = row.status
            while status not in db.FINAL_STATES:
                event: events.OrderStatusChanged = await queue.get()
                status = event.status
                # Данные заказа читаются из базы (не через загрузчик: контекст
                # подписки живёт всё соединение), а состояние берётся из события,
                # чтобы при быстрых переходах не потерять промежуточные.
                order = to_order(await db.get_order(oid))
                order.status = status
                yield order
        finally:
            events.unsubscribe(oid, queue)


schema = strawberry.Schema(query=Query, mutation=Mutation, subscription=Subscription)
