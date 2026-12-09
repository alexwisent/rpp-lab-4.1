"""Тесты паттерна «Состояние»: таблица переходов проверяется целиком.

Запуск из папки lab-3:  python -m unittest -v
"""

import unittest

from library.domain.exceptions import TransitionNotAllowed
from library.domain.states import (
    ALL_EVENTS,
    ALL_STATES,
    Escalated,
    Extended,
    Issued,
    Overdue,
    Refused,
    Reserved,
    Returned,
    ReservationExpired,
)

# Ожидаемая таблица переходов: (состояние, событие) -> следующее состояние
TABLE = {
    (Reserved, "refuse"): Refused,
    (Reserved, "expire_reservation"): ReservationExpired,
    (Reserved, "issue"): Issued,
    (Issued, "extend"): Extended,
    (Issued, "mark_overdue"): Overdue,
    (Issued, "return_book"): Returned,
    (Extended, "mark_overdue"): Overdue,
    (Extended, "return_book"): Returned,
    (Overdue, "return_book"): Returned,
    (Overdue, "escalate"): Escalated,
}


class FakeLoan:
    """Выдача, у которой все условия переходов выполнены."""
    debt_checked = True
    handed_over = True
    registered = True


def fire(state, event):
    method = getattr(state, event)
    if event == "extend":
        return method(FakeLoan(), has_queue=False)
    return method(FakeLoan())


class StateTableTest(unittest.TestCase):
    def test_every_cell_of_transition_table(self):
        # 8 состояний × 7 событий = 56 клеток; разрешено ровно 10
        for state_cls in ALL_STATES:
            for event in ALL_EVENTS:
                with self.subTest(state=state_cls.name, event=event):
                    expected = TABLE.get((state_cls, event))
                    if expected is None:
                        with self.assertRaises(TransitionNotAllowed):
                            fire(state_cls(), event)
                    else:
                        self.assertIsInstance(fire(state_cls(), event), expected)

    def test_allowed_matches_table(self):
        for state_cls in ALL_STATES:
            expected = {event for (s, event) in TABLE if s is state_cls}
            self.assertEqual(set(state_cls.allowed), expected, state_cls.name)

    def test_final_states(self):
        finals = {s for s in ALL_STATES if s().is_final}
        self.assertEqual(finals, {Returned, Refused, ReservationExpired, Escalated})


if __name__ == "__main__":
    unittest.main()
