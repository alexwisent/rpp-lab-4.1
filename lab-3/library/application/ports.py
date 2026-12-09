"""Порты прикладного слоя: часы и внешний участник процесса.

Как и репозитории, это Protocol: прикладной слой знает только,
ЧТО ему нужно, а реализации лежат в adapters/.
"""

from datetime import datetime
from typing import Protocol

from library.domain.value_objects import LoanId, ReaderId


class Clock(Protocol):
    """Текущее время. datetime.now() в домене и сервисе не вызывается —
    поэтому в тестах и через /internal/tick время можно «перевести»."""

    def now(self) -> datetime: ...


class Administration(Protocol):
    """Внешний участник «Администрация библиотеки» (свёрнутый пул BPMN).
    Получает дело о невозвращённой книге."""

    def transfer_case(self, loan_id: LoanId, reader_id: ReaderId, at: datetime) -> None: ...
