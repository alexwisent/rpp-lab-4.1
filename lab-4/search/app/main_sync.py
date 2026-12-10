"""Синхронная версия сервиса поиска (задача 3.3): обработчики объявлены через def.

FastAPI выполняет def-обработчики в пуле потоков (по умолчанию до 40 одновременно).
Запуск:  uvicorn app.main_sync:app --workers 1
"""

from datetime import date

from fastapi import FastAPI
from sqlalchemy import create_engine

from .common import unavailable, validate
from .config import DATABASE_URL
from .service_sync import SearchUnavailable, search

engine = create_engine(DATABASE_URL, pool_size=10, max_overflow=10)
app = FastAPI(title="Поиск авиаперелётов — синхронная версия")


@app.get("/search")
def search_flights(origin: str, destination: str, date: date):
    validate(origin, destination)
    try:
        return search(engine, origin, destination, date)
    except SearchUnavailable:
        return unavailable()


@app.get("/health")
def health():
    return {"status": "ok"}
