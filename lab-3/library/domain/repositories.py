"""Порты репозиториев (Protocol). ЛР3: добавлены all() и list_by_reader()."""

from typing import Protocol

from .aggregates import Book, Loan, Reader
from .value_objects import BookId, LoanId, ReaderId


class BookRepository(Protocol):
    def get(self, book_id: BookId) -> Book: ...
    def save(self, book: Book) -> None: ...


class ReaderRepository(Protocol):
    def get(self, reader_id: ReaderId) -> Reader: ...
    def save(self, reader: Reader) -> None: ...


class LoanRepository(Protocol):
    def next_id(self) -> LoanId: ...
    def get(self, loan_id: LoanId) -> Loan: ...
    def save(self, loan: Loan) -> None: ...
    def all(self) -> list[Loan]: ...                              # для таймеров
    def list_by_reader(self, reader_id: ReaderId) -> list[Loan]: ...  # для проверки задолженности
