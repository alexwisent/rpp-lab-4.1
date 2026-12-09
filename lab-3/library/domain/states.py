"""Жизненный цикл выдачи книги — паттерн «Состояние» (GoF), ЛР3.

Раньше статус был просто текстом (Enum «Выдан» / «Закрыта»), и каждый метод
агрегата сам проверял статус. Теперь каждое состояние — отдельный класс:
- базовый класс LoanState объявляет методы для ВСЕХ событий таблицы переходов,
  и по умолчанию каждый метод запрещает переход (TransitionNotAllowed);
- класс конкретного состояния переопределяет только разрешённые события
  и возвращает объект следующего состояния (сам ничего не присваивает);
- allowed — перечень допустимых в состоянии событий.

Таблица переходов (строки — состояния, столбцы — события):
                       refuse   expire_res.  issue   extend   mark_overdue  return_book  escalate
Забронирована          Отклон.  Бронь снята  Выдана    –          –             –           –
Выдана                   –         –          –     Продлена  Просрочена    Возвращена     –
Продлена                 –         –          –        –      Просрочена    Возвращена     –
Просрочена               –         –          –        –          –         Возвращена   Передана адм.
Возвращена, Отклонена, Бронь снята, Передана администрации — конечные, переходов нет.
"""

from typing import TYPE_CHECKING

from .exceptions import DomainInvariantViolation, TransitionNotAllowed

if TYPE_CHECKING:                       # только для подсказок типов, без циклического импорта
    from .aggregates import Loan


class LoanState:
    """Базовое состояние: все события по умолчанию запрещены."""

    name: str = ""
    allowed: frozenset[str] = frozenset()
    on_hands: bool = False              # книга у читателя (можно просить продление)

    @property
    def is_final(self) -> bool:
        # Конечное состояние — то, из которого нет ни одного перехода
        return not self.allowed

    def refuse(self, loan: "Loan") -> "LoanState":
        raise TransitionNotAllowed(self.name, "refuse")

    def expire_reservation(self, loan: "Loan") -> "LoanState":
        raise TransitionNotAllowed(self.name, "expire_reservation")

    def issue(self, loan: "Loan") -> "LoanState":
        raise TransitionNotAllowed(self.name, "issue")

    def extend(self, loan: "Loan", has_queue: bool) -> "LoanState":
        raise TransitionNotAllowed(self.name, "extend")

    def mark_overdue(self, loan: "Loan") -> "LoanState":
        raise TransitionNotAllowed(self.name, "mark_overdue")

    def return_book(self, loan: "Loan") -> "LoanState":
        raise TransitionNotAllowed(self.name, "return_book")

    def escalate(self, loan: "Loan") -> "LoanState":
        raise TransitionNotAllowed(self.name, "escalate")

    def __repr__(self) -> str:
        return f"<{type(self).__name__}: {self.name}>"


class Reserved(LoanState):
    """Начальное состояние: книга отложена для читателя."""
    name = "Забронирована"
    allowed = frozenset({"refuse", "expire_reservation", "issue"})

    def refuse(self, loan):
        return Refused()

    def expire_reservation(self, loan):
        return ReservationExpired()

    def issue(self, loan):
        # Инвариант, зависящий от состояния: выдать можно только после проверки
        # задолженности и только когда завершены ОБЕ параллельные ветви
        if not loan.debt_checked:
            raise DomainInvariantViolation("Задолженность читателя не проверена")
        if not (loan.handed_over and loan.registered):
            raise DomainInvariantViolation(
                "Выдача не завершена: книга не передана или выдача не зарегистрирована")
        return Issued()


class Issued(LoanState):
    name = "Выдана"
    allowed = frozenset({"extend", "mark_overdue", "return_book"})
    on_hands = True

    def extend(self, loan, has_queue):
        # Данные другого агрегата (очередь книги) приходят параметром
        if has_queue:
            raise DomainInvariantViolation("Продление невозможно: на книгу есть очередь")
        return Extended()

    def mark_overdue(self, loan):
        return Overdue()

    def return_book(self, loan):
        return Returned()


class Extended(LoanState):
    """Срок уже продлевали — второй раз продлить нельзя (extend не разрешён)."""
    name = "Продлена"
    allowed = frozenset({"mark_overdue", "return_book"})
    on_hands = True

    def mark_overdue(self, loan):
        return Overdue()

    def return_book(self, loan):
        return Returned()


class Overdue(LoanState):
    name = "Просрочена"
    allowed = frozenset({"return_book", "escalate"})
    on_hands = True

    def return_book(self, loan):
        return Returned()

    def escalate(self, loan):
        return Escalated()


# ---------- Конечные состояния: не переопределяют ни одного метода ----------

class Returned(LoanState):
    name = "Возвращена"


class Refused(LoanState):
    name = "Отклонена: задолженность"


class ReservationExpired(LoanState):
    name = "Бронь снята"


class Escalated(LoanState):
    name = "Передана администрации"


# Все события таблицы переходов — для документации и тестов
ALL_EVENTS = ("refuse", "expire_reservation", "issue", "extend",
              "mark_overdue", "return_book", "escalate")
ALL_STATES = (Reserved, Issued, Extended, Overdue,
              Returned, Refused, ReservationExpired, Escalated)
