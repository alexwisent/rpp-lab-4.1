"""Веб-адаптер на Flask (ЛР3, раздел IV).

Flask импортируется только здесь: доменный и прикладной слои о нём не знают.
Часы, репозитории и сервис процесса создаются один раз — в create_app().
"""

import dataclasses
import logging
import os
from datetime import date, datetime
from decimal import Decimal
from enum import Enum

from flask import Flask, jsonify, request

from library.adapters.clock import ClockMovedBack, ShiftedClock
from library.adapters.memory import (
    InMemoryAdministration,
    InMemoryBookRepository,
    InMemoryLoanRepository,
    InMemoryReaderRepository,
)
from library.application.gateways import GatewayUnresolved
from library.application.process import LendingProcess
from library.domain.aggregates import Book, Loan, Reader
from library.domain.exceptions import (
    AggregateNotFound,
    DomainInvariantViolation,
    InvalidValueObject,
    TransitionNotAllowed,
)
from library.domain.value_objects import BookId, CatalogNumber, FullName, LoanId, Money, ReaderId

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Преобразование доменных объектов в JSON
# ---------------------------------------------------------------------------
def to_json(value):
    """Рекурсивно превращает value-объекты, даты и события в простые типы."""
    if isinstance(value, Money):
        return str(value.amount)
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        fields = dataclasses.fields(value)
        if len(fields) == 1 and fields[0].name == "value":   # BookId(1) -> 1
            return value.value
        return {f.name: to_json(getattr(value, f.name)) for f in fields}
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, Enum):
        return value.value
    return value


def loan_to_json(loan: Loan) -> dict:
    journal = []
    for event in loan.events:
        item = {"event": type(event).__name__}
        item.update({k: v for k, v in to_json(event).items() if k != "loan_id"})
        journal.append(item)
    return {
        "id": loan.id.value,
        "reader_id": loan.reader_id.value,
        "book_id": loan.book_id.value,
        "status": loan.status,
        "allowed_events": sorted(loan.allowed_events),
        "is_final": loan.is_final,
        "reserved_until": to_json(loan.reserved_until),
        "due_date": to_json(loan.period.due_date) if loan.period else None,
        "fine": str(loan.fine.amount),
        "journal": journal,
    }


def book_to_json(book: Book) -> dict:
    return {"id": book.id.value, "title": book.title, "author": book.author,
            "total_copies": book.total_copies, "available_copies": book.available_copies,
            "queue": [r.value for r in book.queue]}


def reader_to_json(reader: Reader) -> dict:
    return {"id": reader.id.value, "full_name": reader.full_name.value,
            "unpaid_fines": str(reader.unpaid_fines.amount),
            "card_blocked": reader.card_blocked}


# ---------------------------------------------------------------------------
# Разбор входных данных: ошибки -> InvalidValueObject -> 422
# ---------------------------------------------------------------------------
def body() -> dict:
    data = request.get_json(silent=True)
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise InvalidValueObject("Тело запроса должно быть JSON-объектом")
    return data


def int_field(data: dict, name: str) -> int:
    value = data.get(name)
    if not isinstance(value, int) or isinstance(value, bool):
        raise InvalidValueObject(f"Поле {name} обязательно и должно быть целым числом")
    return value


def bool_field(data: dict, name: str) -> bool:
    value = data.get(name)
    if not isinstance(value, bool):
        raise InvalidValueObject(f"Поле {name} обязательно и должно быть true или false")
    return value


# ---------------------------------------------------------------------------
# Начальные данные (база в памяти пустая при каждом запуске)
# ---------------------------------------------------------------------------
def seed(books: InMemoryBookRepository, readers: InMemoryReaderRepository) -> None:
    books.save(Book(BookId(1), CatalogNumber("И-101"), "Мастер и Маргарита", "М. Булгаков", 1))
    books.save(Book(BookId(2), CatalogNumber("И-102"), "Идиот", "Ф. Достоевский", 3))
    books.save(Book(BookId(3), CatalogNumber("И-103"), "Война и мир", "Л. Толстой", 2))
    readers.save(Reader(ReaderId(1), FullName("Иванов Иван")))
    debtor = Reader(ReaderId(2), FullName("Петрова Анна"))
    debtor.add_fine(Money(Decimal("1000")))          # должница — для пути «отказ»
    readers.save(debtor)
    readers.save(Reader(ReaderId(3), FullName("Сидоров Пётр")))
    readers.save(Reader(ReaderId(4), FullName("Смирнова Ольга")))


# ---------------------------------------------------------------------------
# Приложение
# ---------------------------------------------------------------------------
def create_app(clock=None) -> Flask:
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO").upper(),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app = Flask(__name__)
    app.json.ensure_ascii = False                    # кириллица в ответах без \u-кодов
    app.json.sort_keys = False

    # Создаются ОДИН раз при запуске
    clock = clock or ShiftedClock()
    books, readers, loans = InMemoryBookRepository(), InMemoryReaderRepository(), InMemoryLoanRepository()
    administration = InMemoryAdministration()
    seed(books, readers)
    process = LendingProcess(books, readers, loans, clock, administration)

    # ----- общий обработчик исключений (таблица 7 методички) -----
    def error(code: int, name: str, exc: Exception):
        log.warning("%s: %s", name, exc)
        return jsonify({"error": name, "message": str(exc)}), code

    app.register_error_handler(TransitionNotAllowed, lambda e: error(409, "transition_not_allowed", e))
    app.register_error_handler(DomainInvariantViolation, lambda e: error(422, "invariant_violation", e))
    app.register_error_handler(InvalidValueObject, lambda e: error(422, "validation_error", e))
    app.register_error_handler(AggregateNotFound, lambda e: error(404, "not_found", e))
    app.register_error_handler(ClockMovedBack, lambda e: error(422, "clock_moved_back", e))
    app.register_error_handler(GatewayUnresolved, lambda e: error(500, "gateway_unresolved", e))
    app.register_error_handler(404, lambda e: error(404, "not_found", Exception("Адрес не найден")))

    # ----- служебные -----
    @app.get("/health")
    def health():
        return jsonify({"status": "ok", "now": to_json(clock.now())})

    @app.post("/internal/tick")
    def tick():
        data = body()
        if "now" in data:
            try:
                moment = datetime.fromisoformat(data["now"])
            except (TypeError, ValueError):
                raise InvalidValueObject("now должно быть временем ISO 8601, например 2026-10-01T10:00:00")
            clock.move_to(moment)
        fired = process.on_tick()
        return jsonify({"now": to_json(clock.now()), "fired": fired,
                        "administration_cases": administration.cases})

    # ----- справочные -----
    @app.get("/books/<int:book_id>")
    def get_book(book_id):
        return jsonify(book_to_json(books.get(BookId(book_id))))

    @app.get("/readers/<int:reader_id>")
    def get_reader(reader_id):
        return jsonify(reader_to_json(readers.get(ReaderId(reader_id))))

    @app.post("/books/<int:book_id>/queue")
    def join_queue(book_id):
        book = process.join_queue(BookId(book_id), ReaderId(int_field(body(), "reader_id")))
        return jsonify(book_to_json(book))

    # ----- бизнес-операции процесса -----
    @app.post("/loans")
    def reserve():
        data = body()
        loan = process.reserve_book(ReaderId(int_field(data, "reader_id")),
                                    BookId(int_field(data, "book_id")))
        return jsonify(loan_to_json(loan)), 201

    @app.get("/loans/<int:loan_id>")
    def get_loan(loan_id):
        return jsonify(loan_to_json(loans.get(LoanId(loan_id))))

    @app.post("/loans/<int:loan_id>/check-debt")
    def check_debt(loan_id):
        return jsonify(loan_to_json(process.reader_arrived(LoanId(loan_id))))

    @app.post("/loans/<int:loan_id>/issue")
    def issue(loan_id):
        return jsonify(loan_to_json(process.issue_book(LoanId(loan_id))))

    @app.post("/loans/<int:loan_id>/extend")
    def extend(loan_id):
        return jsonify(loan_to_json(process.request_extension(LoanId(loan_id))))

    @app.post("/loans/<int:loan_id>/return")
    def return_book(loan_id):
        damaged = bool_field(body(), "damaged")
        return jsonify(loan_to_json(process.accept_return(LoanId(loan_id), damaged)))

    return app
