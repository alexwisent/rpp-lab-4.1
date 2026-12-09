"""Часы приложения — адаптер для порта Clock."""

from datetime import datetime, timedelta


class ClockMovedBack(Exception):
    """Попытка перевести часы приложения назад."""


class ShiftedClock:
    """Системное время со сдвигом. Сдвиг меняет только POST /internal/tick,
    и только вперёд — так можно «прожить» 3 дня или 30 дней за секунду."""

    def __init__(self) -> None:
        self._offset = timedelta(0)

    def now(self) -> datetime:
        return (datetime.now() + self._offset).replace(microsecond=0)

    def move_to(self, moment: datetime) -> None:
        if moment < self.now():
            raise ClockMovedBack(
                f"Перевод часов назад запрещён: сейчас {self.now().isoformat()}, "
                f"запрошено {moment.isoformat()}")
        self._offset = moment - datetime.now()


class FixedClock:
    """Часы для тестов: время задаётся вручную."""

    def __init__(self, moment: datetime) -> None:
        self._moment = moment

    def now(self) -> datetime:
        return self._moment

    def move_to(self, moment: datetime) -> None:
        if moment < self._moment:
            raise ClockMovedBack("Перевод часов назад запрещён")
        self._moment = moment
