"""Тесты прикладного сервиса: пути процесса P1–P9 из таблицы путей.

Время задаётся через FixedClock — datetime.now() в тестах не нужен.
"""

import unittest
from datetime import datetime, timedelta
from decimal import Decimal

from library.adapters.clock import ClockMovedBack, FixedClock
from library.adapters.memory import (
    InMemoryAdministration,
    InMemoryBookRepository,
    InMemoryLoanRepository,
    InMemoryReaderRepository,
)
from library.adapters.web import seed
from library.application.process import LendingProcess
from library.domain.exceptions import DomainInvariantViolation, TransitionNotAllowed
from library.domain.value_objects import BookId, LoanId, Money, ReaderId

START = datetime(2026, 12, 7, 10, 0)      # понедельник


class ProcessTestCase(unittest.TestCase):
    def setUp(self):
        self.clock = FixedClock(START)
        self.books = InMemoryBookRepository()
        self.readers = InMemoryReaderRepository()
        self.loans = InMemoryLoanRepository()
        self.admin = InMemoryAdministration()
        seed(self.books, self.readers)
        self.process = LendingProcess(self.books, self.readers, self.loans, self.clock, self.admin)

    def later(self, **delta):
        self.clock.move_to(self.clock.now() + timedelta(**delta))
        return self.process.on_tick()

    def issued_loan(self, reader=1, book=2):
        loan = self.process.reserve_book(ReaderId(reader), BookId(book))
        self.process.reader_arrived(loan.id)
        return self.process.issue_book(loan.id)

    # P1 — основной путь
    def test_p1_main_path(self):
        loan = self.issued_loan()
        self.assertEqual(loan.status, "Выдана")
        self.assertEqual(loan.period.due_date, START.date() + timedelta(days=14))
        self.process.accept_return(loan.id, damaged=False)
        self.assertEqual(loan.status, "Возвращена")
        self.assertEqual(loan.fine, Money.zero())
        self.assertEqual(self.books.get(BookId(2)).available_copies, 3)

    # P2 — отказ: задолженность (у читателя 2 неоплаченный штраф)
    def test_p2_debt_refused(self):
        loan = self.process.reserve_book(ReaderId(2), BookId(2))
        self.process.reader_arrived(loan.id)
        self.assertEqual(loan.status, "Отклонена: задолженность")
        self.assertEqual(self.books.get(BookId(2)).available_copies, 3)   # бронь снята

    # P3/P4 — бронь истекла через 3 рабочих дня
    def test_p3_reservation_expired_returns_to_fund(self):
        loan = self.process.reserve_book(ReaderId(1), BookId(1))
        self.later(days=3)                     # четверг — бронь ещё действует (до чт)
        self.assertEqual(loan.status, "Забронирована")
        self.later(days=1)                     # пятница — срок прошёл
        self.assertEqual(loan.status, "Бронь снята")
        self.assertEqual(self.books.get(BookId(1)).available_copies, 1)

    def test_p4_reservation_passed_to_next_reader(self):
        loan = self.process.reserve_book(ReaderId(1), BookId(1))
        self.process.join_queue(BookId(1), ReaderId(3))
        self.later(days=4)
        self.assertEqual(loan.status, "Бронь снята")
        new_loan = self.loans.get(LoanId(2))
        self.assertEqual(new_loan.reader_id, ReaderId(3))
        self.assertEqual(new_loan.status, "Забронирована")
        self.assertEqual(self.books.get(BookId(1)).available_copies, 0)   # экземпляр за новым читателем

    def test_working_days_skip_weekend(self):
        self.clock.move_to(datetime(2026, 12, 11, 10, 0))   # пятница
        loan = self.process.reserve_book(ReaderId(1), BookId(2))
        self.assertEqual(loan.reserved_until.isoformat(), "2026-12-16")  # пн, вт, ср

    # P5 — цикл: продление, затем возврат
    def test_p5_extension_loop(self):
        loan = self.issued_loan()
        self.process.request_extension(loan.id)
        self.assertEqual(loan.status, "Продлена")
        self.assertEqual(loan.period.due_date, START.date() + timedelta(days=21))
        self.process.request_extension(loan.id)        # второй раз — отказ, состояние то же
        self.assertEqual(loan.status, "Продлена")
        self.assertEqual(type(loan.events[-1]).__name__, "ExtensionRefused")

    def test_extension_refused_when_queue(self):
        loan = self.issued_loan()
        self.process.join_queue(BookId(2), ReaderId(3))
        self.process.request_extension(loan.id)
        self.assertEqual(loan.status, "Выдана")
        with self.assertRaises(DomainInvariantViolation):
            loan.extend(has_queue=True, now=self.clock.now())

    # P6 — повреждение и просрочка: штраф 1000 + 1000
    def test_p6_damage_and_late(self):
        loan = self.issued_loan()
        self.later(days=16)
        self.assertEqual(loan.status, "Просрочена")
        self.process.accept_return(loan.id, damaged=True)
        self.assertEqual(loan.fine, Money(Decimal("2000")))
        self.assertEqual(self.readers.get(ReaderId(1)).unpaid_fines, Money(Decimal("2000")))

    # P7 — напоминание за 2 дня (непрерывающий таймер)
    def test_p7_reminder(self):
        loan = self.issued_loan()
        fired = self.later(days=12)
        self.assertIn({"loan_id": 1, "timer": "reminder"}, fired)
        self.assertEqual(loan.status, "Выдана")       # состояние не меняется
        self.assertEqual(self.later(hours=1), [])     # повторно не отправляется

    # P9 — 30 дней после срока
    def test_p9_escalation(self):
        loan = self.issued_loan()
        self.later(days=14 + 30)
        self.assertEqual(loan.status, "Передана администрации")
        self.assertTrue(self.readers.get(ReaderId(1)).card_blocked)
        self.assertEqual(len(self.admin.cases), 1)
        # заблокированный читатель получает отказ в следующей выдаче
        other = self.process.reserve_book(ReaderId(1), BookId(3))
        self.process.reader_arrived(other.id)
        self.assertEqual(other.status, "Отклонена: задолженность")

    # Недопустимые события и инварианты
    def test_invalid_events(self):
        loan = self.process.reserve_book(ReaderId(1), BookId(2))
        with self.assertRaises(TransitionNotAllowed):
            self.process.accept_return(loan.id, damaged=False)
        with self.assertRaises(TransitionNotAllowed):
            self.process.request_extension(loan.id)
        with self.assertRaises(DomainInvariantViolation):   # без проверки задолженности
            self.process.issue_book(loan.id)
        self.assertEqual(loan.status, "Забронирована")

    def test_status_has_no_setter(self):
        loan = self.process.reserve_book(ReaderId(1), BookId(2))
        with self.assertRaises(AttributeError):
            loan.status = "Выдана"

    def test_clock_cannot_go_back(self):
        with self.assertRaises(ClockMovedBack):
            self.clock.move_to(START - timedelta(days=1))


if __name__ == "__main__":
    unittest.main()
