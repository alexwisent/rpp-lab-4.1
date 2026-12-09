"""Условия исключающих шлюзов BPMN — функции-предикаты.

Для каждого шлюза — пара взаимоисключающих предикатов, которые вместе
покрывают все случаи. Если не выполнился ни один (ошибка схемы или кода),
выбрасывается GatewayUnresolved — приложение ответит 500.
"""

from dataclasses import dataclass

from library.domain.aggregates import Book, Loan
from library.domain.value_objects import Money


class GatewayUnresolved(Exception):
    """Ни одно условие исключающего шлюза не выполнено."""

    def __init__(self, gateway: str) -> None:
        super().__init__(f"Шлюз «{gateway}»: ни одно условие не выполнено")


@dataclass(frozen=True)
class ReaderDebt:
    """Результат задачи «Проверить задолженность читателя»."""
    overdue_books: int          # выдачи в состоянии «Просрочена» / «Передана администрации»
    unpaid_fines: Money
    card_blocked: bool


@dataclass(frozen=True)
class Inspection:
    """Результат задачи «Осмотреть книгу» — её выполняет библиотекарь."""
    damaged: bool


# ---------- Шлюз «Есть задолженность?» ----------
def has_debt(debt: ReaderDebt) -> bool:
    return debt.overdue_books > 0 or debt.unpaid_fines.amount > 0 or debt.card_blocked


def no_debt(debt: ReaderDebt) -> bool:
    return debt.overdue_books == 0 and debt.unpaid_fines.amount == 0 and not debt.card_blocked


# ---------- Шлюз «Продление возможно?» ----------
# Да: срок ещё не продлевали (событие extend разрешено) И очереди на книгу нет
def extension_possible(loan: Loan, book: Book) -> bool:
    return "extend" in loan.allowed_events and not book.has_queue


def extension_impossible(loan: Loan, book: Book) -> bool:
    return "extend" not in loan.allowed_events or book.has_queue


# ---------- Шлюз «Есть повреждения?» ----------
def book_damaged(inspection: Inspection) -> bool:
    return inspection.damaged is True


def book_intact(inspection: Inspection) -> bool:
    return inspection.damaged is False


# ---------- Шлюз «Есть очередь на книгу?» ----------
def queue_exists(book: Book) -> bool:
    return book.has_queue


def queue_empty(book: Book) -> bool:
    return not book.has_queue
