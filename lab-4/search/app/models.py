"""Рейс и маршрут — простые неизменяемые структуры данных."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Flight:
    carrier: str
    flight_number: str
    origin: str
    destination: str
    departure: datetime
    arrival: datetime
    price: int
    source: str            # «own» — собственная база, иначе имя поставщика


@dataclass(frozen=True)
class Route:
    legs: tuple[Flight, ...]

    @property
    def price(self) -> int:                # стоимость маршрута = сумма цен рейсов
        return sum(f.price for f in self.legs)


def flight_from_json(item: dict, source: str) -> Flight:
    return Flight(item["carrier"], item["flight_number"], item["origin"], item["destination"],
                  datetime.fromisoformat(item["departure"]), datetime.fromisoformat(item["arrival"]),
                  int(item["price"]), source)


def route_to_json(route: Route) -> dict:
    return {
        "price": route.price,
        "transfers": len(route.legs) - 1,
        "legs": [{
            "carrier": f.carrier, "flight_number": f.flight_number,
            "origin": f.origin, "destination": f.destination,
            "departure": f.departure.isoformat(), "arrival": f.arrival.isoformat(),
            "price": f.price, "source": f.source,
        } for f in route.legs],
    }
