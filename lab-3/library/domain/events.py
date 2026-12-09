"""Доменные события выдачи книги (ЛР3).

Событие фиксирует факт, который уже произошёл, поэтому называется
глаголом в прошедшем времени и не изменяется (frozen=True).
События складываются в журнал агрегата Loan. События с пометкой
«сообщение» — это потоки сообщений BPMN к читателю или администрации.
"""

from dataclasses import dataclass
from datetime import date, datetime

from .value_objects import BookId, LoanId, Money, ReaderId


@dataclass(frozen=True)
class LoanReserved:
    """Книга забронирована. Сообщение читателю: бронь оформлена."""
    loan_id: LoanId
    occurred_at: datetime
    reader_id: ReaderId
    book_id: BookId
    reserved_until: date


@dataclass(frozen=True)
class DebtCheckPassed:
    """Задолженности у читателя нет."""
    loan_id: LoanId
    occurred_at: datetime


@dataclass(frozen=True)
class IssueRefused:
    """Сообщение читателю: в выдаче отказано."""
    loan_id: LoanId
    occurred_at: datetime
    reason: str


@dataclass(frozen=True)
class BookHandedOver:
    """Библиотекарь передал книгу читателю (параллельная ветвь 1)."""
    loan_id: LoanId
    occurred_at: datetime


@dataclass(frozen=True)
class LoanRegistered:
    """Система зарегистрировала выдачу и срок (параллельная ветвь 2)."""
    loan_id: LoanId
    occurred_at: datetime
    due_date: date


@dataclass(frozen=True)
class BookIssued:
    """Обе ветви завершены — книга выдана."""
    loan_id: LoanId
    occurred_at: datetime
    due_date: date


@dataclass(frozen=True)
class ReminderSent:
    """Сообщение читателю: до конца срока осталось два дня."""
    loan_id: LoanId
    occurred_at: datetime
    due_date: date


@dataclass(frozen=True)
class LoanExtended:
    """Сообщение читателю: срок продлён на 7 дней."""
    loan_id: LoanId
    occurred_at: datetime
    new_due_date: date


@dataclass(frozen=True)
class ExtensionRefused:
    """Сообщение читателю: в продлении отказано."""
    loan_id: LoanId
    occurred_at: datetime
    reason: str


@dataclass(frozen=True)
class LoanOverdue:
    """Срок возврата истёк, книга не возвращена."""
    loan_id: LoanId
    occurred_at: datetime


@dataclass(frozen=True)
class DamageActDrawn:
    """Библиотекарь составил акт о повреждении книги."""
    loan_id: LoanId
    occurred_at: datetime


@dataclass(frozen=True)
class BookReturned:
    """Книга возвращена, выдача закрыта, штраф зафиксирован."""
    loan_id: LoanId
    occurred_at: datetime
    returned_on: date
    fine: Money


@dataclass(frozen=True)
class ReservationExpired:
    """Сообщение читателю: бронь снята, читатель не пришёл за 3 рабочих дня."""
    loan_id: LoanId
    occurred_at: datetime


@dataclass(frozen=True)
class BookPassedToNextReader:
    """Книга передана следующему читателю в очереди."""
    loan_id: LoanId
    occurred_at: datetime
    next_reader_id: ReaderId
    new_loan_id: LoanId


@dataclass(frozen=True)
class BookReturnedToFund:
    """Очереди нет — книга вернулась в фонд."""
    loan_id: LoanId
    occurred_at: datetime


@dataclass(frozen=True)
class LoanEscalated:
    """30 дней после срока: читательский билет заблокирован."""
    loan_id: LoanId
    occurred_at: datetime


@dataclass(frozen=True)
class CaseTransferredToAdministration:
    """Сообщение администрации: дело передано."""
    loan_id: LoanId
    occurred_at: datetime
