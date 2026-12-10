"""Синхронная логика поиска (задача 3.3).

Поставщики опрашиваются ПО ОЧЕРЕДИ библиотекой requests, пауза перед
повтором — time.sleep, база данных — SQLAlchemy Core с драйвером psycopg.
"""

import time
from datetime import date, datetime, timedelta

import requests
from sqlalchemy import Engine, select

from .config import MAX_ROUTES, RETRY_PAUSE_S, SUPPLIER_BUDGET_S, SUPPLIERS
from .models import Flight, flight_from_json, route_to_json
from .routing import build_routes
from .schema import flights


class SupplierFailed(Exception):
    """Поставщик не ответил за 2 секунды или повтор тоже завершился ошибкой."""


class SearchUnavailable(Exception):
    """Не ответил ни один поставщик и в собственной базе нет рейсов на дату."""


def load_own_flights(engine: Engine, day: date) -> list[Flight]:
    """Рейсы собственной базы за дату (по индексу ix_flights_departure_time)."""
    start = datetime.combine(day, datetime.min.time())
    query = select(flights).where(flights.c.departure_time >= start,
                                  flights.c.departure_time < start + timedelta(days=1))
    with engine.connect() as conn:
        rows = conn.execute(query).all()
    return [Flight(r.carrier, r.flight_number, r.origin, r.destination,
                   r.departure_time, r.arrival_time, r.price, "own") for r in rows]


def fetch_supplier(name: str, url: str, day: date) -> list[Flight]:
    """Запрос к поставщику: 2 с на всё, при ошибке — один повтор через 200 мс."""
    deadline = time.monotonic() + SUPPLIER_BUDGET_S            # общий срок для поставщика
    for attempt in (1, 2):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            # requests принимает тайм-аут на каждый вызов — передаём оставшееся время
            r = requests.get(f"{url}/flights", params={"date": day.isoformat()}, timeout=remaining)
            if r.status_code == 200:
                return [flight_from_json(item, name) for item in r.json()]
        except requests.Timeout:
            break                                              # не ответил за отведённое время
        except requests.RequestException:
            pass                                               # сетевая ошибка — как ответ 500
        # Ошибка: повтор имеет смысл, только если после паузы время ещё осталось
        if attempt == 1 and deadline - time.monotonic() > RETRY_PAUSE_S:
            time.sleep(RETRY_PAUSE_S)
        else:
            break
    raise SupplierFailed(name)


def search(engine: Engine, origin: str, destination: str, day: date) -> dict:
    started = time.perf_counter()
    all_flights = load_own_flights(engine, day)
    own_count = len(all_flights)
    failed = []
    for name, url in SUPPLIERS:                                # по очереди
        try:
            all_flights += fetch_supplier(name, url, day)
        except SupplierFailed:
            failed.append(name)
    if len(failed) == len(SUPPLIERS) and own_count == 0:
        raise SearchUnavailable()
    routes = build_routes(all_flights, origin, destination, day, MAX_ROUTES)
    return {
        "routes": [route_to_json(r) for r in routes],
        "failed_suppliers": failed,
        "processing_ms": round((time.perf_counter() - started) * 1000, 1),
    }
