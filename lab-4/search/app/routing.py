"""Составление маршрутов — чистая функция без сети и базы данных (задача 3.3, п. 4).

Правила регламента:
- маршрут прямой или не более чем с двумя пересадками (до 3 рейсов);
- все рейсы маршрута вылетают в дату поиска;
- пересадка — в аэропорту прилёта предыдущего рейса, между рейсами от 1 до 6 часов;
- аэропорты в маршруте не повторяются;
- стоимость маршрута = сумма цен рейсов; в ответ — 20 самых дешёвых.
"""

import heapq
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import date, timedelta

from .models import Flight, Route

MIN_LAYOVER = timedelta(hours=1)
MAX_LAYOVER = timedelta(hours=6)


def _index(flights: list[Flight]):
    """Рейсы, сгруппированные по аэропорту вылета и отсортированные по времени вылета."""
    by_origin: dict[str, list[Flight]] = defaultdict(list)
    for f in flights:
        by_origin[f.origin].append(f)
    index = {}
    for airport, items in by_origin.items():
        items.sort(key=lambda f: f.departure)
        index[airport] = (items, [f.departure for f in items])   # список для bisect
    return index


def _connections(index, prev: Flight) -> list[Flight]:
    """Рейсы из аэропорта прилёта prev, вылетающие через 1–6 часов после прилёта."""
    if prev.destination not in index:
        return []
    items, departures = index[prev.destination]
    lo = bisect_left(departures, prev.arrival + MIN_LAYOVER)
    hi = bisect_right(departures, prev.arrival + MAX_LAYOVER)
    return items[lo:hi]


def build_routes(flights: list[Flight], origin: str, destination: str, day: date,
                 limit: int = 20) -> list[Route]:
    # Все рейсы маршрута должны вылетать в дату поиска
    todays = [f for f in flights if f.departure.date() == day]
    index = _index(todays)
    if origin not in index:
        return []

    routes: list[Route] = []
    for f1 in index[origin][0]:
        if f1.destination == destination:                       # прямой рейс
            routes.append(Route((f1,)))
            continue
        for f2 in _connections(index, f1):                      # одна пересадка
            if f2.destination == destination:
                routes.append(Route((f1, f2)))
                continue
            if f2.destination in (origin, f1.destination):      # аэропорты не повторяются
                continue
            for f3 in _connections(index, f2):                  # две пересадки
                if f3.destination == destination:
                    routes.append(Route((f1, f2, f3)))
    # 20 самых дешёвых; при равной цене — с меньшим числом пересадок
    return heapq.nsmallest(limit, routes, key=lambda r: (r.price, len(r.legs)))
