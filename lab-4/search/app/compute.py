"""Вычислительная часть поиска для версии 4.3 — выполняется в отдельном процессе.

Функция получает «сырые» данные (строки базы и тела ответов поставщиков в байтах)
и сама делает всю процессорную работу: разбор JSON, создание объектов рейсов,
составление маршрутов и сериализацию ответа. Цикл событий в основном процессе
в это время свободен.

Функция должна быть на верхнем уровне модуля: пул процессов передаёт её
в рабочий процесс по имени (pickle).
"""

import json
from datetime import date

from .config import MAX_ROUTES
from .models import Flight, flight_from_json, route_to_json
from .routing import build_routes


def routes_json(own_rows: list[tuple], supplier_bodies: list[tuple[str, bytes]],
                origin: str, destination: str, day_iso: str) -> bytes:
    """Вернуть готовый JSON-массив 20 самых дешёвых маршрутов (в байтах)."""
    flights = [Flight(*row, "own") for row in own_rows]          # строки собственной базы
    for name, body in supplier_bodies:
        flights += [flight_from_json(item, name) for item in json.loads(body)]
    routes = build_routes(flights, origin, destination, date.fromisoformat(day_iso), MAX_ROUTES)
    return json.dumps([route_to_json(r) for r in routes], ensure_ascii=False).encode("utf-8")


def warm_up() -> int:
    """Пустая задача: при запуске заранее поднимает рабочие процессы пула."""
    return 0
