"""Версия 4.3: вычисления в процессе дают тот же результат, что и build_routes напрямую."""

import json
import unittest
from datetime import date, datetime

from app.compute import routes_json
from app.models import Flight, route_to_json
from app.routing import build_routes

D = date(2027, 1, 10)


class ComputeTest(unittest.TestCase):
    def test_same_as_build_routes(self):
        own = [("SU", "SU1", "SVO", "OVB", datetime(2027, 1, 10, 6), datetime(2027, 1, 10, 10), 5000)]
        supplier = [{"carrier": "P1", "flight_number": "P1100", "origin": "OVB", "destination": "VVO",
                     "departure": "2027-01-10T12:00:00", "arrival": "2027-01-10T17:00:00", "price": 6000},
                    {"carrier": "P1", "flight_number": "P1101", "origin": "SVO", "destination": "VVO",
                     "departure": "2027-01-10T08:00:00", "arrival": "2027-01-10T16:00:00", "price": 30000}]
        body = routes_json(own, [("P1", json.dumps(supplier).encode())], "SVO", "VVO", D.isoformat())

        flights = [Flight(*own[0], "own")] + [
            Flight(f["carrier"], f["flight_number"], f["origin"], f["destination"],
                   datetime.fromisoformat(f["departure"]), datetime.fromisoformat(f["arrival"]),
                   f["price"], "P1") for f in supplier]
        expected = [route_to_json(r) for r in build_routes(flights, "SVO", "VVO", D)]
        self.assertEqual(json.loads(body), expected)
        self.assertEqual([r["price"] for r in expected], [11000, 30000])


if __name__ == "__main__":
    unittest.main()
