"""Проверки чистой функции build_routes (без сети и базы)."""

import unittest
from datetime import date, datetime, timedelta

from app.models import Flight
from app.routing import build_routes

D = date(2027, 1, 10)


def f(num, o, d, dep, arr, price):
    """Рейс в дату D; dep и arr — часы (дробные), arr может быть > 24."""
    base = datetime(2027, 1, 10)
    return Flight("SU", num, o, d, base + timedelta(hours=dep), base + timedelta(hours=arr), price, "own")


class RoutingTest(unittest.TestCase):
    def test_direct_and_transfers(self):
        flights = [
            f("1", "SVO", "VVO", 8, 16, 30000),       # прямой
            f("2", "SVO", "OVB", 6, 10, 5000),
            f("3", "OVB", "VVO", 12, 17, 6000),       # пересадка 2 ч
            f("4", "OVB", "IKT", 11, 13, 2000),       # пересадка 1 ч
            f("5", "IKT", "VVO", 15, 18, 3000),       # 2 пересадки
        ]
        routes = build_routes(flights, "SVO", "VVO", D)
        self.assertEqual([r.price for r in routes], [10000, 11000, 30000])
        self.assertEqual([len(r.legs) for r in routes], [3, 2, 1])

    def test_layover_limits(self):
        flights = [
            f("1", "SVO", "OVB", 6, 10, 1000),
            f("2", "OVB", "VVO", 10.5, 15, 1000),     # 30 мин — мало
            f("3", "OVB", "VVO", 16.5, 20, 1000),     # 6,5 ч — много
            f("4", "OVB", "VVO", 16, 20, 1000),       # ровно 6 ч — можно
        ]
        routes = build_routes(flights, "SVO", "VVO", D)
        self.assertEqual([r.legs[1].flight_number for r in routes], ["4"])

    def test_no_repeated_airports_and_max_two_transfers(self):
        flights = [
            f("1", "SVO", "OVB", 1, 3, 100),
            f("2", "OVB", "SVO", 4, 6, 100),          # возврат в SVO — запрещено
            f("3", "SVO", "VVO", 7, 9, 100),
            f("4", "OVB", "IKT", 4, 6, 100),
            f("5", "IKT", "KHV", 7, 9, 100),
            f("6", "KHV", "VVO", 10, 12, 100),        # это была бы 3-я пересадка
        ]
        routes = build_routes(flights, "SVO", "VVO", D)
        # Остаётся только прямой рейс 3: путь 1→2→3 повторяет SVO, путь 1→4→5→6 — три пересадки
        self.assertEqual([[l.flight_number for l in r.legs] for r in routes], [["3"]])

    def test_only_search_date_and_top_20(self):
        flights = [f(str(i), "SVO", "VVO", 1, 3, 1000 + i) for i in range(30)]
        flights.append(f("x", "SVO", "VVO", 25, 27, 1))   # вылет на следующий день
        routes = build_routes(flights, "SVO", "VVO", D)
        self.assertEqual(len(routes), 20)
        self.assertEqual(routes[0].price, 1000)


if __name__ == "__main__":
    unittest.main()
