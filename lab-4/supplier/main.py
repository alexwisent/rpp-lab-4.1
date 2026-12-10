"""Заглушка поставщика (авиаперевозчика), задача 3.2.

Параметры из таблицы 1 методички задаются переменными окружения:
  SUPPLIER_NAME   — имя поставщика (код перевозчика), например P1
  DELAY_MS        — средняя задержка ответа, мс (300 / 500 / 800)
  JITTER          — разброс задержки, доля (0.3 = ±30 %)
  ERROR_RATE      — доля ответов с ошибкой 500 (0.05)
  SLOW_RATE       — доля ответов с задержкой 3 с (0 / 0 / 0.10)
  SLOW_DELAY_S    — длительность «медленного» ответа, с (3)
  FLIGHTS_PER_DAY — рейсов в сутки (500)
"""

import asyncio
import os
import random
from datetime import date, datetime, timedelta

from fastapi import FastAPI, HTTPException, Query

NAME = os.getenv("SUPPLIER_NAME", "P1")
DELAY_MS = float(os.getenv("DELAY_MS", "300"))
JITTER = float(os.getenv("JITTER", "0.3"))
ERROR_RATE = float(os.getenv("ERROR_RATE", "0.05"))
SLOW_RATE = float(os.getenv("SLOW_RATE", "0"))
SLOW_DELAY_S = float(os.getenv("SLOW_DELAY_S", "3"))
FLIGHTS_PER_DAY = int(os.getenv("FLIGHTS_PER_DAY", "500"))

# Те же 30 аэропортов, что и в собственной базе сервиса поиска
AIRPORTS = ["SVO", "DME", "VKO", "LED", "KZN", "OVB", "SVX", "KRR", "AER", "ROV",
            "UFA", "KUF", "CEK", "PEE", "MRV", "VOG", "KJA", "IKT", "KHV", "VVO",
            "TJM", "OMS", "SGC", "NJC", "AAQ", "MCX", "GOJ", "ARH", "MMK", "KGD"]

app = FastAPI(title=f"Поставщик {NAME}")


def generate_flights(day: date) -> list[dict]:
    """Рейсы поставщика за дату. Генератор с начальным значением из имени
    поставщика и даты: для одной даты рейсы всегда одинаковые."""
    rnd = random.Random(f"{NAME}-{day.isoformat()}")
    start = datetime.combine(day, datetime.min.time())
    flights = []
    for i in range(FLIGHTS_PER_DAY):
        origin, destination = rnd.sample(AIRPORTS, 2)
        departure = start + timedelta(minutes=rnd.randrange(0, 24 * 60))
        arrival = departure + timedelta(minutes=rnd.randint(60, 360))   # полёт 1–6 ч
        flights.append({
            "carrier": NAME,
            "flight_number": f"{NAME}{100 + i}",
            "origin": origin,
            "destination": destination,
            "departure": departure.isoformat(),
            "arrival": arrival.isoformat(),
            "price": rnd.randrange(3000, 25000, 10),
        })
    return flights


@app.get("/flights")
async def flights(date_: date = Query(alias="date")):
    # Задержки и ошибки — модулем random БЕЗ начального значения, независимо от данных.
    # Иначе ошибка для одной даты повторялась бы всегда и повтор не помогал бы.
    if random.random() < SLOW_RATE:
        delay = SLOW_DELAY_S                                   # «медленный» ответ: 3 с
    else:
        delay = DELAY_MS / 1000 * random.uniform(1 - JITTER, 1 + JITTER)
    await asyncio.sleep(delay)          # asyncio.sleep: заглушка не блокирует цикл событий
    if random.random() < ERROR_RATE:
        raise HTTPException(status_code=500, detail="Внутренняя ошибка поставщика")
    return generate_flights(date_)


@app.get("/health")
async def health():
    return {"status": "ok", "supplier": NAME}
