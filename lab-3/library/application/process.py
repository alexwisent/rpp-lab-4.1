"""Прикладной сервис процесса «Выдача книги» (LendingProcess), ЛР3.

Каждой задаче BPMN-схемы соответствует метод с её названием:
  «Забронировать книгу»               -> reserve_book
  «Проверить задолженность читателя»  -> check_reader_debt
  «Отказать в выдаче»                 -> refuse_issue
  «Выдать книгу читателю»             -> hand_over_book     (библиотекарь)
  «Зарегистрировать выдачу»           -> register_loan      (система)
  «Продлить срок на 7 дней»           -> extend_loan
  «Отказать в продлении»              -> refuse_extension
  «Осмотреть книгу»                   -> inspect_book       (библиотекарь, принимает результат)
  «Составить акт о повреждении»       -> draw_damage_act    (библиотекарь)
  «Закрыть выдачу и начислить штраф»  -> close_loan
  «Отправить напоминание»             -> send_reminder      (таймер)
  «Зафиксировать просрочку»           -> mark_overdue       (таймер)
  «Заблокировать читательский билет»  -> block_reader_card  (таймер)
  «Передать дело администрации»       -> transfer_case_to_administration
  «Передать книгу следующему читателю»-> pass_to_next_reader (таймер брони)
  «Вернуть книгу в фонд»              -> return_to_fund

Методы верхнего уровня (reader_arrived, issue_book, request_extension,
accept_return, on_tick) проходят участок схемы от сообщения до следующего
ожидания, включая шлюзы. Состояние выдачи меняется только методами агрегата.
"""

import logging

from library.domain.aggregates import Book, Loan
from library.domain.exceptions import TransitionNotAllowed
from library.domain.repositories import BookRepository, LoanRepository, ReaderRepository
from library.domain.value_objects import BookId, LoanId, Money, ReaderId

from .gateways import (
    GatewayUnresolved,
    Inspection,
    ReaderDebt,
    book_damaged,
    book_intact,
    extension_impossible,
    extension_possible,
    has_debt,
    no_debt,
    queue_empty,
    queue_exists,
)
from .ports import Administration, Clock

log = logging.getLogger(__name__)

# Состояния выдачи, которые считаются задолженностью читателя
DEBT_STATUSES = {"Просрочена", "Передана администрации"}


class LendingProcess:
    def __init__(self, books: BookRepository, readers: ReaderRepository,
                 loans: LoanRepository, clock: Clock, administration: Administration) -> None:
        self._books = books
        self._readers = readers
        self._loans = loans
        self._clock = clock
        self._administration = administration

    # =====================================================================
    # Начало процесса: сообщение «Запрос на бронирование»
    # =====================================================================
    def reserve_book(self, reader_id: ReaderId, book_id: BookId) -> Loan:
        """Задача «Забронировать книгу» (система)."""
        self._readers.get(reader_id)                 # читатель должен существовать
        book = self._books.get(book_id)
        book.take_copy()                             # экземпляр откладывается для читателя
        loan = Loan(self._loans.next_id(), book.id, reader_id, self._clock.now())
        self._books.save(book)
        self._loans.save(loan)
        log.info("Выдача %s: книга %s забронирована", loan.id.value, book_id.value)
        return loan

    def join_queue(self, book_id: BookId, reader_id: ReaderId) -> Book:
        """Встать в очередь на книгу (вне процесса; нужно для шлюзов про очередь)."""
        self._readers.get(reader_id)
        book = self._books.get(book_id)
        book.enqueue(reader_id)
        self._books.save(book)
        return book

    # =====================================================================
    # Сообщение «Читатель пришёл» -> проверка -> шлюз «Есть задолженность?»
    # =====================================================================
    def check_reader_debt(self, reader_id: ReaderId) -> ReaderDebt:
        """Задача «Проверить задолженность читателя» (библиотекарь)."""
        reader = self._readers.get(reader_id)
        overdue = sum(1 for other in self._loans.list_by_reader(reader_id)
                      if other.status in DEBT_STATUSES)
        return ReaderDebt(overdue, reader.unpaid_fines, reader.card_blocked)

    def refuse_issue(self, loan: Loan, debt: ReaderDebt) -> None:
        """Задача «Отказать в выдаче» -> исход «Выдача отклонена: задолженность»."""
        reason = (f"просроченных книг: {debt.overdue_books}, "
                  f"неоплаченных штрафов: {debt.unpaid_fines}"
                  + (", билет заблокирован" if debt.card_blocked else ""))
        loan.refuse(reason, self._clock.now())
        # бронь отменена — отложенный экземпляр возвращается на полку
        book = self._books.get(loan.book_id)
        book.put_copy_back()
        self._books.save(book)

    def reader_arrived(self, loan_id: LoanId) -> Loan:
        loan = self._loans.get(loan_id)
        if "issue" not in loan.allowed_events:       # пришёл не в то время — 409 до проверки
            raise TransitionNotAllowed(loan.status, "check_debt")
        debt = self.check_reader_debt(loan.reader_id)
        if has_debt(debt):
            self.refuse_issue(loan, debt)
        elif no_debt(debt):
            loan.record_debt_check_passed(self._clock.now())
        else:
            raise GatewayUnresolved("Есть задолженность?")
        self._loans.save(loan)
        return loan

    # =====================================================================
    # Параллельный шлюз: [Выдать книгу читателю ǁ Зарегистрировать выдачу]
    # =====================================================================
    def hand_over_book(self, loan: Loan) -> None:
        """Задача «Выдать книгу читателю» (библиотекарь), ветвь 1."""
        loan.record_handed_over(self._clock.now())

    def register_loan(self, loan: Loan) -> None:
        """Задача «Зарегистрировать выдачу» (система), ветвь 2: срок 14 дней."""
        loan.register(self._clock.now())

    def issue_book(self, loan_id: LoanId) -> Loan:
        loan = self._loans.get(loan_id)
        if "issue" not in loan.allowed_events:
            raise TransitionNotAllowed(loan.status, "issue")
        # Ветви выполняются последовательно; агрегат помнит, какие завершены
        self.hand_over_book(loan)
        self.register_loan(loan)
        # Параллельное слияние: переход только когда завершены обе ветви
        loan.issue(self._clock.now())
        self._loans.save(loan)
        return loan

    # =====================================================================
    # Сообщение «Запрос на продление» -> шлюз «Продление возможно?» -> цикл
    # =====================================================================
    def extend_loan(self, loan: Loan, book: Book) -> None:
        """Задача «Продлить срок на 7 дней»."""
        loan.extend(book.has_queue, self._clock.now())

    def refuse_extension(self, loan: Loan, book: Book) -> None:
        """Задача «Отказать в продлении»."""
        reason = ("на книгу есть очередь" if book.has_queue
                  else "срок уже продлевался или книга просрочена")
        loan.refuse_extension(reason, self._clock.now())

    def request_extension(self, loan_id: LoanId) -> Loan:
        loan = self._loans.get(loan_id)
        if "return_book" not in loan.allowed_events:   # книга не на руках у читателя
            raise TransitionNotAllowed(loan.status, "extend")
        book = self._books.get(loan.book_id)
        if extension_possible(loan, book):
            self.extend_loan(loan, book)
        elif extension_impossible(loan, book):
            self.refuse_extension(loan, book)
        else:
            raise GatewayUnresolved("Продление возможно?")
        self._loans.save(loan)
        return loan                              # процесс снова ждёт возврата (цикл)

    # =====================================================================
    # Сообщение «Книга возвращена» -> осмотр -> шлюз «Есть повреждения?»
    # =====================================================================
    def inspect_book(self, damaged: bool) -> Inspection:
        """Задача «Осмотреть книгу»: выполняет библиотекарь, система
        только получает результат осмотра."""
        return Inspection(damaged=damaged)

    def draw_damage_act(self, loan: Loan) -> None:
        """Задача «Составить акт о повреждении» (библиотекарь)."""
        loan.record_damage_act(self._clock.now())

    def close_loan(self, loan: Loan) -> Money:
        """Задача «Закрыть выдачу и начислить штраф» (система)."""
        fine = loan.return_book(self._clock.now())
        book = self._books.get(loan.book_id)
        book.put_copy_back()
        self._books.save(book)
        if fine.amount > 0:
            reader = self._readers.get(loan.reader_id)
            reader.add_fine(fine)
            self._readers.save(reader)
        return fine

    def accept_return(self, loan_id: LoanId, damaged: bool) -> Loan:
        loan = self._loans.get(loan_id)
        if "return_book" not in loan.allowed_events:
            raise TransitionNotAllowed(loan.status, "return_book")
        inspection = self.inspect_book(damaged)
        if book_damaged(inspection):
            self.draw_damage_act(loan)
        elif book_intact(inspection):
            pass                                  # ветвь «нет» сразу идёт к слиянию
        else:
            raise GatewayUnresolved("Есть повреждения?")
        self.close_loan(loan)
        self._loans.save(loan)
        return loan

    # =====================================================================
    # События таймера
    # =====================================================================
    def pass_to_next_reader(self, expired: Loan, book: Book) -> None:
        """Задача «Передать книгу следующему читателю»: экземпляр остаётся
        отложенным, для следующего читателя начинается новая выдача."""
        now = self._clock.now()
        next_reader = book.pop_next_reader()
        new_loan = Loan(self._loans.next_id(), book.id, next_reader, now)
        self._loans.save(new_loan)
        expired.record_passed_to_next(next_reader, new_loan.id, now)

    def return_to_fund(self, expired: Loan, book: Book) -> None:
        """Задача «Вернуть книгу в фонд»."""
        book.put_copy_back()
        expired.record_returned_to_fund(self._clock.now())

    def send_reminder(self, loan: Loan) -> bool:
        """Задача «Отправить напоминание» (непрерывающий таймер)."""
        return loan.on_reminder_due(self._clock.now())

    def mark_overdue(self, loan: Loan) -> bool:
        """Задача «Зафиксировать просрочку» (непрерывающий таймер)."""
        return loan.on_due_date_passed(self._clock.now())

    def block_reader_card(self, loan: Loan) -> None:
        """Задача «Заблокировать читательский билет»."""
        reader = self._readers.get(loan.reader_id)
        reader.block_card()
        self._readers.save(reader)

    def transfer_case_to_administration(self, loan: Loan) -> None:
        """Задача «Передать дело администрации»: сообщение внешнему участнику."""
        now = self._clock.now()
        self._administration.transfer_case(loan.id, loan.reader_id, now)
        loan.record_case_transferred(now)

    def on_tick(self) -> list[dict]:
        """Проверить сроки у всех выдач. Возвращает список сработавших таймеров."""
        now = self._clock.now()
        fired: list[dict] = []
        for loan in self._loans.all():
            # Таймер «3 рабочих дня» на задаче «Ожидать читателя»
            if "expire_reservation" in loan.allowed_events and loan.on_reservation_expired(now):
                book = self._books.get(loan.book_id)
                if queue_exists(book):
                    self.pass_to_next_reader(loan, book)
                elif queue_empty(book):
                    self.return_to_fund(loan, book)
                else:
                    raise GatewayUnresolved("Есть очередь на книгу?")
                self._books.save(book)
                fired.append({"loan_id": loan.id.value, "timer": "reservation_expired"})
            # Непрерывающие таймеры на задаче «Ожидать возврат книги»
            if "mark_overdue" in loan.allowed_events:
                if self.send_reminder(loan):
                    fired.append({"loan_id": loan.id.value, "timer": "reminder"})
                if self.mark_overdue(loan):
                    fired.append({"loan_id": loan.id.value, "timer": "due_date_passed"})
            # Прерывающий таймер «срок + 30 дней»
            if "escalate" in loan.allowed_events and loan.on_escalation_due(now):
                self.block_reader_card(loan)
                self.transfer_case_to_administration(loan)
                fired.append({"loan_id": loan.id.value, "timer": "escalation"})
            self._loans.save(loan)
        return fired
