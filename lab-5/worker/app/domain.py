"""Доменный слой worker: расчёт баллов по операциям касс (задача 2.1, п. 2).

Здесь нет ни aio-pika, ни SQLAlchemy — только правила бонусной программы.
Данные из базы (баланс, найденная покупка) передаются сюда готовыми.
"""

from dataclasses import dataclass
from decimal import ROUND_FLOOR, Decimal
from enum import Enum

ACCRUAL_PERCENT = Decimal("5")      # за покупку начисляется 5 % суммы чека
REDEEM_LIMIT_PERCENT = Decimal("30")  # баллами можно оплатить не более 30 % чека


class OperationType(str, Enum):
    PURCHASE = "purchase"   # покупка
    RETURN = "return"       # возврат
    REDEEM = "redeem"       # оплата баллами


class Status(str, Enum):
    APPLIED = "applied"
    REJECTED = "rejected"


class RejectReason(str, Enum):
    """Причины отклонения — в порядке таблицы 3 методички."""
    DUPLICATE_PURCHASE = "duplicate_purchase"
    PURCHASE_NOT_FOUND = "purchase_not_found"
    CUSTOMER_MISMATCH = "customer_mismatch"
    ALREADY_RETURNED = "already_returned"
    LIMIT_EXCEEDED = "limit_exceeded"
    INSUFFICIENT_BALANCE = "insufficient_balance"


class InvalidOperation(ValueError):
    """Операция не соответствует формату (обычно отсеивается ещё в api)."""


@dataclass(frozen=True)
class Operation:
    """Операция кассы в том виде, в каком она пришла из очереди."""
    operation_id: str
    type: OperationType
    customer_id: str
    store_id: str
    check_number: str
    amount: Decimal | None = None   # сумма чека: покупка и оплата баллами
    points: int | None = None       # баллы к списанию: только оплата баллами

    def __post_init__(self):
        if self.type in (OperationType.PURCHASE, OperationType.REDEEM):
            if self.amount is None or self.amount <= 0:
                raise InvalidOperation("amount должен быть положительным")
        if self.type is OperationType.REDEEM and (self.points is None or self.points <= 0):
            raise InvalidOperation("points должен быть целым положительным")


@dataclass(frozen=True)
class PurchaseInfo:
    """Принятая покупка, на которую ссылается возврат."""
    customer_id: str
    points_accrued: int     # сколько баллов было начислено за этот чек


@dataclass(frozen=True)
class Context:
    """Сведения из базы, нужные для решения по операции."""
    balance: int                                # текущий баланс покупателя
    purchase_exists: bool = False               # есть принятая покупка с этим номером чека
    purchase: PurchaseInfo | None = None        # эта покупка (для возврата)
    already_returned: bool = False              # по покупке уже был принятый возврат


@dataclass(frozen=True)
class Decision:
    """Результат расчёта: что записать в операцию и в счёт."""
    status: Status
    points_delta: int           # > 0 начисление, < 0 списание, 0 у отклонённой
    balance_after: int
    reject_reason: RejectReason | None = None


def accrual_points(amount: Decimal) -> int:
    """5 % суммы чека, дробная часть отбрасывается."""
    return int((amount * ACCRUAL_PERCENT / 100).to_integral_value(rounding=ROUND_FLOOR))


def _apply(balance: int, delta: int) -> Decision:
    return Decision(Status.APPLIED, delta, balance + delta)


def _reject(balance: int, reason: RejectReason) -> Decision:
    # У отклонённой операции баланс не меняется
    return Decision(Status.REJECTED, 0, balance, reason)


def decide(op: Operation, ctx: Context) -> Decision:
    """Рассчитать изменение баллов или причину отказа."""
    if op.type is OperationType.PURCHASE:
        if ctx.purchase_exists:
            return _reject(ctx.balance, RejectReason.DUPLICATE_PURCHASE)
        # Начисление сначала погашает долг: баланс мог быть отрицательным
        return _apply(ctx.balance, accrual_points(op.amount))

    if op.type is OperationType.RETURN:
        if ctx.purchase is None:
            return _reject(ctx.balance, RejectReason.PURCHASE_NOT_FOUND)
        if ctx.purchase.customer_id != op.customer_id:
            return _reject(ctx.balance, RejectReason.CUSTOMER_MISMATCH)
        if ctx.already_returned:
            return _reject(ctx.balance, RejectReason.ALREADY_RETURNED)
        # Списываются все баллы за чек, даже если баланс уйдёт в минус
        return _apply(ctx.balance, -ctx.purchase.points_accrued)

    if op.type is OperationType.REDEEM:
        # points > 30 % суммы чека  <=>  points * 100 > amount * 30 (без округлений)
        if Decimal(op.points) * 100 > op.amount * REDEEM_LIMIT_PERCENT:
            return _reject(ctx.balance, RejectReason.LIMIT_EXCEEDED)
        if op.points > ctx.balance:
            return _reject(ctx.balance, RejectReason.INSUFFICIENT_BALANCE)
        return _apply(ctx.balance, -op.points)

    raise InvalidOperation(f"неизвестный вид операции: {op.type}")
