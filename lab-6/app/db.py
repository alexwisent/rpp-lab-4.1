"""Таблицы и функции чтения данных.

Модуль не зависит от strawberry: его используют сервисы, команда заполнения
базы и схема GraphQL.
"""
import enum
import os
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    select,
)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql+asyncpg://food:food@localhost:5432/food"
)
# Задача 4.1: каждый выполняемый SQL-запрос выводится в журнал приложения.
# SQL_ECHO=0 отключает вывод (например, для тестов).
SQL_ECHO = os.getenv("SQL_ECHO", "1") not in ("0", "false", "False", "")

engine = create_async_engine(DATABASE_URL, echo=SQL_ECHO)
Session = async_sessionmaker(engine, expire_on_commit=False)


class OrderStatus(enum.Enum):
    CREATED = "CREATED"
    ACCEPTED = "ACCEPTED"
    READY = "READY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


FINAL_STATES = frozenset({OrderStatus.DELIVERED, OrderStatus.CANCELLED})

MONEY = Numeric(10, 2)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Restaurant(Base):
    __tablename__ = "restaurants"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    address: Mapped[str] = mapped_column(String(300))


class Dish(Base):
    __tablename__ = "dishes"
    __table_args__ = (CheckConstraint("price >= 0", name="dish_price_non_negative"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    restaurant_id: Mapped[int] = mapped_column(
        ForeignKey("restaurants.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    price: Mapped[Decimal] = mapped_column(MONEY)


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    restaurant_id: Mapped[int] = mapped_column(ForeignKey("restaurants.id"), index=True)
    customer_name: Mapped[str] = mapped_column(String(200))
    delivery_address: Mapped[str] = mapped_column(String(300))
    status: Mapped[OrderStatus] = mapped_column(
        Enum(OrderStatus, name="order_status"), index=True, default=OrderStatus.CREATED
    )
    cancel_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    total: Mapped[Decimal] = mapped_column(MONEY)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )


class OrderItem(Base):
    """Позиция заказа. Составной ключ (заказ, блюдо): одно блюдо — одна позиция."""

    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("quantity BETWEEN 1 AND 20", name="order_item_quantity_range"),
    )

    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), primary_key=True
    )
    dish_id: Mapped[int] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    quantity: Mapped[int] = mapped_column(Integer)
    price: Mapped[Decimal] = mapped_column(MONEY)  # цена за порцию на момент оформления


async def create_tables() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


# --- чтение по одному идентификатору -------------------------------------------


async def get_restaurant(restaurant_id: int) -> Restaurant | None:
    async with Session() as session:
        return await session.get(Restaurant, restaurant_id)


async def get_dish(dish_id: int) -> Dish | None:
    async with Session() as session:
        return await session.get(Dish, dish_id)


async def get_order(order_id: int) -> Order | None:
    async with Session() as session:
        return await session.get(Order, order_id)


async def get_items(order_id: int) -> list[OrderItem]:
    async with Session() as session:
        rows = await session.scalars(
            select(OrderItem)
            .where(OrderItem.order_id == order_id)
            .order_by(OrderItem.dish_id)
        )
        return list(rows)


async def list_dishes(restaurant_id: int) -> list[Dish]:
    """Все блюда ресторана одним SQL-запросом."""
    async with Session() as session:
        rows = await session.scalars(
            select(Dish).where(Dish.restaurant_id == restaurant_id).order_by(Dish.id)
        )
        return list(rows)


# --- чтение по списку идентификаторов (один SQL-запрос на вызов) ----------------


async def get_restaurants(ids: list[int]) -> dict[int, Restaurant]:
    async with Session() as session:
        rows = await session.scalars(select(Restaurant).where(Restaurant.id.in_(ids)))
        return {row.id: row for row in rows}


async def get_dishes(ids: list[int]) -> dict[int, Dish]:
    async with Session() as session:
        rows = await session.scalars(select(Dish).where(Dish.id.in_(ids)))
        return {row.id: row for row in rows}


async def get_items_by_orders(order_ids: list[int]) -> dict[int, list[OrderItem]]:
    async with Session() as session:
        rows = await session.scalars(
            select(OrderItem)
            .where(OrderItem.order_id.in_(order_ids))
            .order_by(OrderItem.order_id, OrderItem.dish_id)
        )
        result: dict[int, list[OrderItem]] = {}
        for row in rows:
            result.setdefault(row.order_id, []).append(row)
        return result


# --- списки ---------------------------------------------------------------------


async def list_orders(status: OrderStatus | None = None) -> list[Order]:
    """Заказы в заданном состоянии (или все), новые первыми."""
    query = select(Order).order_by(Order.created_at.desc(), Order.id.desc())
    if status is not None:
        query = query.where(Order.status == status)
    async with Session() as session:
        return list(await session.scalars(query))


async def list_restaurants() -> list[Restaurant]:
    async with Session() as session:
        return list(await session.scalars(select(Restaurant).order_by(Restaurant.id)))
