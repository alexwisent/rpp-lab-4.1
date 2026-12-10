"""Задача 4.1: обработчики объявлены через async def, остальной код НЕ изменён.

Внутри async def по-прежнему вызываются блокирующие requests.get, time.sleep
и синхронный SQLAlchemy. Такой обработчик выполняется прямо в цикле событий
и останавливает его целиком: пока идёт один поиск, другие запросы
(в том числе GET /health) ждут.
Запуск:  uvicorn app.main_async_naive:app --workers 1
"""

from datetime import date

from fastapi import FastAPI
from sqlalchemy import create_engine

from .common import unavailable, validate
from .config import DATABASE_URL
from .service_sync import SearchUnavailable, search

engine = create_engine(DATABASE_URL, pool_size=10, max_overflow=10)
app = FastAPI(title="Поиск авиаперелётов — async def без асинхронных вызовов")


@app.get("/search")
async def search_flights(origin: str, destination: str, date: date):
    validate(origin, destination)
    try:
        return search(engine, origin, destination, date)   # блокирующий вызов в цикле событий
    except SearchUnavailable:
        return unavailable()


@app.get("/health")
async def health():
    return {"status": "ok"}
