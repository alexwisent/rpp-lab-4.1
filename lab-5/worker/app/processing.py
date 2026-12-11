"""Обработка одной операции в одной транзакции (задача 2.3, п. 2).

Читает из базы данные для решения, вызывает доменный слой,
сохраняет операцию и новый баланс. Ничего не знает о RabbitMQ.
"""

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation as DecimalError

from sqlalchemy import and_, exists, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from .db import accounts, operations
from .domain import (Context, InvalidOperation, Operation, OperationType,
                     PurchaseInfo, Status, decide)


def parse_operation(data: dict) -> Operation:
    """Словарь из сообщения -> доменная операция. Ошибка формата -> InvalidOperation."""
    try:
        amount = data.get("amount")
        points = data.get("points")
        return Operation(
            operation_id=str(data["operation_id"]),
            type=OperationType(data["type"]),
            customer_id=str(data["customer_id"]),
            store_id=str(data["store_id"]),
            check_number=str(data["check_number"]),
            amount=Decimal(str(amount)) if amount is not None else None,
            points=int(points) if points is not None else None,
        )
    except (KeyError, ValueError, TypeError, DecimalError) as exc:
        raise InvalidOperation(f"неверный формат операции: {exc}") from exc


def row_to_event(row) -> dict:
    """Строка таблицы operations -> событие «операция обработана» (раздел III)."""
    return {
        "operation_id": row.operation_id,
        "type": row.type,
        "customer_id": row.customer_id,
        "store_id": row.store_id,
        "status": row.status,
        "points_delta": row.points_delta,
        "balance_after": row.balance_after,
        "reject_reason": row.reject_reason,
        "processed_at": row.processed_at.isoformat(),
    }


async def _load_context(conn, op: Operation) -> Context:
    # Счёт создаётся с нулевым балансом при первой операции покупателя
    await conn.execute(insert(accounts).values(customer_id=op.customer_id, balance=0)
                       .on_conflict_do_nothing(index_elements=["customer_id"]))
    # FOR UPDATE — строка счёта заблокирована до конца транзакции
    balance = (await conn.execute(
        select(accounts.c.balance).where(accounts.c.customer_id == op.customer_id).with_for_update()
    )).scalar_one()

    applied_purchase = and_(operations.c.type == "purchase", operations.c.status == "applied",
                            operations.c.check_number == op.check_number)
    purchase_row = (await conn.execute(
        select(operations.c.customer_id, operations.c.points_delta).where(applied_purchase)
    )).first()
    purchase = PurchaseInfo(purchase_row.customer_id, purchase_row.points_delta) if purchase_row else None

    already_returned = False
    if op.type is OperationType.RETURN:
        already_returned = (await conn.execute(select(exists().where(and_(
            operations.c.type == "return", operations.c.status == "applied",
            operations.c.check_number == op.check_number))))).scalar_one()

    return Context(balance=balance, purchase_exists=purchase is not None,
                   purchase=purchase, already_returned=already_returned)


def parse_occurred_at(data: dict) -> datetime:
    """Время операции на кассе (ISO 8601 с часовым поясом)."""
    try:
        value = datetime.fromisoformat(str(data["occurred_at"]))
    except (KeyError, ValueError) as exc:
        raise InvalidOperation(f"неверное occurred_at: {exc}") from exc
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


async def process_operation(engine: AsyncEngine, data: dict) -> dict:
    """Обработать операцию и вернуть событие для публикации.

    Если операция с таким номером уже обработана (повторная доставка сообщения),
    баллы второй раз не начисляются — возвращается сохранённый результат.
    """
    op = parse_operation(data)
    occurred_at = parse_occurred_at(data)
    async with engine.begin() as conn:                     # одна транзакция
        saved = (await conn.execute(
            select(operations).where(operations.c.operation_id == op.operation_id)
        )).first()
        if saved is not None:
            return row_to_event(saved)

        ctx = await _load_context(conn, op)
        decision = decide(op, ctx)                         # доменный слой
        processed_at = datetime.now(timezone.utc)

        row = (await conn.execute(insert(operations).values(
            operation_id=op.operation_id, type=op.type.value, customer_id=op.customer_id,
            store_id=op.store_id, check_number=op.check_number, amount=op.amount,
            points_delta=decision.points_delta, balance_after=decision.balance_after,
            status=decision.status.value,
            reject_reason=decision.reject_reason.value if decision.reject_reason else None,
            occurred_at=occurred_at, processed_at=processed_at,
        ).returning(*operations.c))).one()

        if decision.status is Status.APPLIED:
            await conn.execute(accounts.update()
                               .where(accounts.c.customer_id == op.customer_id)
                               .values(balance=decision.balance_after))
    # Выход из engine.begin() = COMMIT; событие возвращается только после фиксации
    return row_to_event(row)
