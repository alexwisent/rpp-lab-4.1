"""Таблица рейсов собственной базы (SQLAlchemy Core), задача 3.1."""

from sqlalchemy import Column, DateTime, Index, Integer, MetaData, String, Table

metadata = MetaData()

flights = Table(
    "flights", metadata,
    Column("id", Integer, primary_key=True),
    Column("carrier", String(3), nullable=False),          # перевозчик
    Column("flight_number", String(10), nullable=False),   # номер рейса
    Column("origin", String(3), nullable=False),           # аэропорт вылета
    Column("destination", String(3), nullable=False),      # аэропорт прилёта
    Column("departure_time", DateTime, nullable=False),    # время вылета
    Column("arrival_time", DateTime, nullable=False),      # время прилёта
    Column("price", Integer, nullable=False),              # цена, руб.
)

# Индекс для выборки рейсов за дату: WHERE departure_time >= :day AND departure_time < :day + 1
Index("ix_flights_departure_time", flights.c.departure_time)
