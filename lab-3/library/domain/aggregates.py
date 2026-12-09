"""Агрегаты библиотеки: Book, Reader, Loan.

Правила из ЛР2 сохранены: состояние в закрытых полях, снаружи только чтение
через @property, изменения — только методами корня агрегата.

Изменения ЛР3 (таблица 3 отчёта):
- Book: очередь читателей на книгу;
- Reader: неоплаченные штрафы и блокировка читательского билета;
- Loan: статус стал объектом-состоянием (паттерн State), выдача начинается
  с бронирования, добавлены продление, таймеры on_...(now) и журнал событий.
"""

from datetime import date, datetime, timedelta

from . import events as ev
from .exceptions import DomainInvariantViolation, InvalidValueObject, TransitionNotAllowed
from .states import Escalated, LoanState, Reserved
from .value_objects import (
    DAMAGE_FINE,
    LATE_RETURN_FINE,
    BookId,
    CatalogNumber,
    FullName,
    LoanId,
    LoanPeriod,
    Money,
    ReaderId,
    add_working_days,
)

# Сроки регламента — в одном месте
RESERVATION_WORKING_DAYS = 3        # бронь действует три рабочих дня
LOAN_DAYS = 14                      # книга выдаётся на 14 дней
EXTENSION_DAYS = 7                  # продление на 7 дней, один раз
REMINDER_BEFORE = timedelta(days=2)    # напоминание за 2 дня до срока
ESCALATION_AFTER = timedelta(days=30)  # 30 дней после срока — администрации


class Book:
    """Корень агрегата «Книга»: счётчик экземпляров и очередь читателей.

    Инвариант 1 (ЛР2): нельзя взять экземпляр, если свободных нет.
    """

    def __init__(self, book_id: BookId, catalog_number: CatalogNumber,
                 title: str, author: str, total_copies: int) -> None:
        if not title.strip() or not author.strip():
            raise InvalidValueObject("Название и автор книги обязательны")
        if not isinstance(total_copies, int) or total_copies <= 0:
            raise DomainInvariantViolation("У книги должен быть хотя бы один экземпляр")
        self._id = book_id
        self._catalog_number = catalog_number
        self._title = title
        self._author = author
        self._total_copies = total_copies
        self._available_copies = total_copies
        self._queue: list[ReaderId] = []          # ЛР3: очередь на книгу

    @property
    def id(self) -> BookId:
        return self._id

    @property
    def catalog_number(self) -> CatalogNumber:
        return self._catalog_number

    @property
    def title(self) -> str:
        return self._title

    @property
    def author(self) -> str:
        return self._author

    @property
    def total_copies(self) -> int:
        return self._total_copies

    @property
    def available_copies(self) -> int:
        return self._available_copies

    @property
    def queue(self) -> tuple[ReaderId, ...]:
        return tuple(self._queue)

    @property
    def has_queue(self) -> bool:
        return bool(self._queue)

    def take_copy(self) -> None:
        if self._available_copies == 0:
            raise DomainInvariantViolation(
                f"Нет свободных экземпляров книги «{self._title}» — встаньте в очередь")
        self._available_copies -= 1

    def put_copy_back(self) -> None:
        if self._available_copies == self._total_copies:
            raise DomainInvariantViolation("Все экземпляры уже на полке — возвращать нечего")
        self._available_copies += 1

    def enqueue(self, reader_id: ReaderId) -> None:
        """Поставить читателя в очередь (один читатель — одно место)."""
        if reader_id in self._queue:
            raise DomainInvariantViolation("Читатель уже стоит в очереди на эту книгу")
        self._queue.append(reader_id)

    def pop_next_reader(self) -> ReaderId:
        """Взять первого читателя из очереди."""
        if not self._queue:
            raise DomainInvariantViolation("Очередь на книгу пуста")
        return self._queue.pop(0)


class Reader:
    """Корень агрегата «Читатель». ЛР3: штрафы и блокировка билета."""

    def __init__(self, reader_id: ReaderId, full_name: FullName) -> None:
        self._id = reader_id
        self._full_name = full_name
        self._unpaid_fines = Money.zero()
        self._card_blocked = False

    @property
    def id(self) -> ReaderId:
        return self._id

    @property
    def full_name(self) -> FullName:
        return self._full_name

    @property
    def unpaid_fines(self) -> Money:
        return self._unpaid_fines

    @property
    def card_blocked(self) -> bool:
        return self._card_blocked

    def add_fine(self, fine: Money) -> None:
        self._unpaid_fines = self._unpaid_fines + fine

    def pay_fines(self) -> None:
        self._unpaid_fines = Money.zero()

    def block_card(self) -> None:
        self._card_blocked = True


class Loan:
    """Корень агрегата «Выдача книги» — от бронирования до закрытия.

    Текущее состояние хранится в закрытом поле _state (объект класса из
    states.py). Публичного сеттера нет: status — только для чтения.
    Порядок в каждом методе события: сначала переход (он может выбросить
    исключение), потом изменение данных — при ошибке агрегат не меняется.
    """

    def __init__(self, loan_id: LoanId, book_id: BookId, reader_id: ReaderId,
                 reserved_at: datetime) -> None:
        self._id = loan_id
        self._book_id = book_id                 # связь с другими агрегатами — только ID
        self._reader_id = reader_id
        self._reserved_at = reserved_at
        self._reserved_until = add_working_days(reserved_at.date(), RESERVATION_WORKING_DAYS)
        self._state: LoanState = Reserved()
        # признаки выполнения задач процесса
        self._debt_checked = False
        self._handed_over = False               # параллельная ветвь 1
        self._registered = False                # параллельная ветвь 2
        self._reminder_sent = False
        self._damaged = False
        self._period: LoanPeriod | None = None
        self._returned_on: date | None = None
        self._fine = Money.zero()
        self._events: list = [ev.LoanReserved(loan_id, reserved_at, reader_id, book_id,
                                              self._reserved_until)]

    # ---------- только чтение ----------
    @property
    def id(self) -> LoanId:
        return self._id

    @property
    def book_id(self) -> BookId:
        return self._book_id

    @property
    def reader_id(self) -> ReaderId:
        return self._reader_id

    @property
    def status(self) -> str:
        return self._state.name

    @property
    def allowed_events(self) -> frozenset[str]:
        return self._state.allowed

    @property
    def is_final(self) -> bool:
        return self._state.is_final

    @property
    def reserved_at(self) -> datetime:
        return self._reserved_at

    @property
    def reserved_until(self) -> date:
        return self._reserved_until

    @property
    def period(self) -> LoanPeriod | None:
        return self._period

    @property
    def debt_checked(self) -> bool:
        return self._debt_checked

    @property
    def handed_over(self) -> bool:
        return self._handed_over

    @property
    def registered(self) -> bool:
        return self._registered

    @property
    def reminder_sent(self) -> bool:
        return self._reminder_sent

    @property
    def damaged(self) -> bool:
        return self._damaged

    @property
    def returned_on(self) -> date | None:
        return self._returned_on

    @property
    def fine(self) -> Money:
        return self._fine

    @property
    def events(self) -> tuple:
        return tuple(self._events)

    # ---------- вспомогательные проверки ----------
    def _require_allowed(self, event: str, action: str) -> None:
        """Действие без смены состояния допустимо, только если в текущем
        состоянии разрешено указанное событие. Иначе — 409."""
        if event not in self._state.allowed:
            raise TransitionNotAllowed(self.status, action)

    def _require_on_hands(self, action: str) -> None:
        if not self._state.on_hands:
            raise TransitionNotAllowed(self.status, action)

    # ---------- задачи процесса без смены состояния ----------
    def record_debt_check_passed(self, now: datetime) -> None:
        """Задача «Проверить задолженность читателя»: задолженности нет."""
        self._require_allowed("issue", "check_debt")
        self._debt_checked = True
        self._events.append(ev.DebtCheckPassed(self._id, now))

    def record_handed_over(self, now: datetime) -> None:
        """Параллельная ветвь 1: библиотекарь передал книгу."""
        self._require_allowed("issue", "hand_over")
        if not self._debt_checked:
            raise DomainInvariantViolation("Нельзя передать книгу без проверки задолженности")
        self._handed_over = True
        self._events.append(ev.BookHandedOver(self._id, now))

    def register(self, now: datetime) -> None:
        """Параллельная ветвь 2: система регистрирует выдачу на 14 дней."""
        self._require_allowed("issue", "register")
        if not self._debt_checked:
            raise DomainInvariantViolation("Нельзя зарегистрировать выдачу без проверки задолженности")
        self._period = LoanPeriod.starting(now.date(), LOAN_DAYS)
        self._registered = True
        self._events.append(ev.LoanRegistered(self._id, now, self._period.due_date))

    def refuse_extension(self, reason: str, now: datetime) -> None:
        """Задача «Отказать в продлении»: состояние не меняется."""
        self._require_on_hands("refuse_extension")
        self._events.append(ev.ExtensionRefused(self._id, now, reason))

    def record_damage_act(self, now: datetime) -> None:
        """Задача «Составить акт о повреждении»."""
        self._require_allowed("return_book", "draw_damage_act")
        self._damaged = True
        self._events.append(ev.DamageActDrawn(self._id, now))

    def record_passed_to_next(self, next_reader_id: ReaderId, new_loan_id: LoanId,
                              now: datetime) -> None:
        self._events.append(ev.BookPassedToNextReader(self._id, now, next_reader_id, new_loan_id))

    def record_returned_to_fund(self, now: datetime) -> None:
        self._events.append(ev.BookReturnedToFund(self._id, now))

    def record_case_transferred(self, now: datetime) -> None:
        if not isinstance(self._state, Escalated):
            raise TransitionNotAllowed(self.status, "transfer_case")
        self._events.append(ev.CaseTransferredToAdministration(self._id, now))

    # ---------- события таблицы переходов ----------
    def refuse(self, reason: str, now: datetime) -> None:
        self._state = self._state.refuse(self)
        self._events.append(ev.IssueRefused(self._id, now, reason))

    def issue(self, now: datetime) -> None:
        """Слияние параллельных ветвей: переход «Забронирована → Выдана»."""
        self._state = self._state.issue(self)
        self._events.append(ev.BookIssued(self._id, now, self._period.due_date))

    def extend(self, has_queue: bool, now: datetime) -> None:
        self._state = self._state.extend(self, has_queue)
        self._period = self._period.extended(EXTENSION_DAYS)
        self._reminder_sent = False             # напомним заново к новому сроку
        self._events.append(ev.LoanExtended(self._id, now, self._period.due_date))

    def return_book(self, now: datetime) -> Money:
        """Задача «Закрыть выдачу и начислить штраф». Возвращает штраф."""
        self._state = self._state.return_book(self)
        returned_on = now.date()
        fine = Money.zero()
        if self._period.is_overdue_on(returned_on):
            fine = fine + LATE_RETURN_FINE      # просрочка — 1000 руб.
        if self._damaged:
            fine = fine + DAMAGE_FINE           # повреждение — 1000 руб.
        self._fine = fine
        self._returned_on = returned_on
        self._events.append(ev.BookReturned(self._id, now, returned_on, fine))
        return fine

    # ---------- события таймера: on_<событие>(now) ----------
    # Каждый метод сам проверяет, наступил ли срок, и возвращает True,
    # если событие сработало.

    def on_reservation_expired(self, now: datetime) -> bool:
        """Граничный таймер «3 рабочих дня» на задаче «Ожидать читателя»."""
        if now.date() <= self._reserved_until:
            return False
        self._state = self._state.expire_reservation(self)
        self._events.append(ev.ReservationExpired(self._id, now))
        return True

    def on_reminder_due(self, now: datetime) -> bool:
        """Непрерывающий таймер «за 2 дня до срока»: состояние не меняется."""
        self._require_allowed("mark_overdue", "send_reminder")
        if self._reminder_sent or now.date() < self._period.due_date - REMINDER_BEFORE:
            return False
        if now.date() > self._period.due_date:  # срок уже прошёл — напоминать поздно
            return False
        self._reminder_sent = True
        self._events.append(ev.ReminderSent(self._id, now, self._period.due_date))
        return True

    def on_due_date_passed(self, now: datetime) -> bool:
        """Непрерывающий таймер «срок возврата истёк»."""
        if now.date() <= self._period.due_date:
            return False
        self._state = self._state.mark_overdue(self)
        self._events.append(ev.LoanOverdue(self._id, now))
        return True

    def on_escalation_due(self, now: datetime) -> bool:
        """Прерывающий таймер «срок + 30 дней»."""
        if now.date() < self._period.due_date + ESCALATION_AFTER:
            return False
        self._state = self._state.escalate(self)
        self._events.append(ev.LoanEscalated(self._id, now))
        return True
