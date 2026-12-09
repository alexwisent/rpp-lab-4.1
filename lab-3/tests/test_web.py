"""Тесты веб-адаптера: коды ответов из таблицы 7 методички."""

import unittest
from datetime import datetime

from library.adapters.clock import FixedClock
from library.adapters.web import create_app


class WebTestCase(unittest.TestCase):
    def setUp(self):
        self.client = create_app(FixedClock(datetime(2026, 12, 7, 10, 0))).test_client()

    def test_health(self):
        self.assertEqual(self.client.get("/health").status_code, 200)

    def test_get_loan_shows_state_events_journal(self):
        self.client.post("/loans", json={"reader_id": 1, "book_id": 2})
        data = self.client.get("/loans/1").get_json()
        self.assertEqual(data["status"], "Забронирована")
        self.assertEqual(data["allowed_events"], ["expire_reservation", "issue", "refuse"])
        self.assertEqual(data["journal"][0]["event"], "LoanReserved")

    def test_409_and_state_unchanged(self):
        self.client.post("/loans", json={"reader_id": 1, "book_id": 2})
        r = self.client.post("/loans/1/return", json={"damaged": False})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.get_json()["error"], "transition_not_allowed")
        self.assertEqual(self.client.get("/loans/1").get_json()["status"], "Забронирована")

    def test_422_validation(self):
        r = self.client.post("/loans", json={"reader_id": "abc", "book_id": 2})
        self.assertEqual(r.status_code, 422)
        r = self.client.post("/loans", json={"reader_id": 0, "book_id": 2})
        self.assertEqual(r.status_code, 422)

    def test_404(self):
        self.assertEqual(self.client.get("/loans/999").status_code, 404)

    def test_tick_back_is_422(self):
        r = self.client.post("/internal/tick", json={"now": "2020-01-01T00:00:00"})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.get_json()["error"], "clock_moved_back")


if __name__ == "__main__":
    unittest.main()
