"""Доменные исключения предметной области «Библиотека».

Иерархия из ЛР2 сохранена, добавлено TransitionNotAllowed (ЛР3).
"""


class DomainError(Exception):
    """Базовый класс всех доменных ошибок."""


class InvalidValueObject(DomainError):
    """Объект-значение создаётся с недопустимыми данными."""


class DomainInvariantViolation(DomainError):
    """Операция нарушает инвариант агрегата."""


class AggregateNotFound(DomainError):
    """Агрегат с таким идентификатором не найден в репозитории."""


class TransitionNotAllowed(DomainError):
    """ЛР3: событие недопустимо в текущем состоянии сущности."""

    def __init__(self, state: str, event: str) -> None:
        self.state = state
        self.event = event
        super().__init__(f"Событие {event} недопустимо в состоянии «{state}»")
