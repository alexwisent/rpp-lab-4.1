"""Настройки сервиса поиска — из переменных окружения."""

import os
from datetime import date

# Строка подключения для синхронного драйвера psycopg (задача 3.3)
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+psycopg://flights:flights@localhost:5432/flights")
# Для асинхронной версии (задача 4.2) — тот же адрес с драйвером asyncpg
DATABASE_URL_ASYNC = os.getenv("DATABASE_URL_ASYNC", DATABASE_URL.replace("+psycopg", "+asyncpg"))

# Поставщики: «имя=адрес» через запятую
SUPPLIERS = [tuple(item.split("=", 1)) for item in os.getenv(
    "SUPPLIER_URLS",
    "P1=http://localhost:8001,P2=http://localhost:8002,P3=http://localhost:8003",
).split(",")]

SUPPLIER_BUDGET_S = float(os.getenv("SUPPLIER_BUDGET_S", "2.0"))   # 2 с на поставщика, включая повтор
RETRY_PAUSE_S = float(os.getenv("RETRY_PAUSE_S", "0.2"))           # пауза перед повтором 200 мс
MAX_ROUTES = 20                                                     # 20 самых дешёвых маршрутов

# Собственная база: 1500 рейсов в сутки на 120 дней
START_DATE = date.fromisoformat(os.getenv("START_DATE", "2027-01-01"))
DAYS = 120
FLIGHTS_PER_DAY = 1500
