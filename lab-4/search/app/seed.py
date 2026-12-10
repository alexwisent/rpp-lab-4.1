"""Генератор и загрузка собственной базы рейсов (задача 3.1).

1500 рейсов в сутки между 30 аэропортами на 120 дней (180 000 строк).
Генератор создаётся с постоянным начальным значением random.Random(42),
поэтому при повторном запуске получаются те же рейсы.
Запуск:  python -m app.seed
"""

import random
import time
from datetime import datetime, timedelta

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import OperationalError

from .airports import AIRPORTS
from .config import DATABASE_URL, DAYS, FLIGHTS_PER_DAY, START_DATE
from .schema import flights, metadata

CARRIERS = ["SU", "S7", "U6", "DP", "UT", "N4"]


def generate():
    """Рейсы по дням: кортежи (carrier, number, origin, destination, dep, arr, price)."""
    rnd = random.Random(42)
    for d in range(DAYS):
        day_start = datetime.combine(START_DATE + timedelta(days=d), datetime.min.time())
        for _ in range(FLIGHTS_PER_DAY):
            carrier = rnd.choice(CARRIERS)
            origin, destination = rnd.sample(AIRPORTS, 2)
            departure = day_start + timedelta(minutes=rnd.randrange(0, 24 * 60))
            arrival = departure + timedelta(minutes=rnd.randint(60, 360))   # 1–6 часов
            price = rnd.randrange(3000, 25000, 10)
            yield (carrier, f"{carrier}{rnd.randint(1000, 9999)}", origin, destination,
                   departure, arrival, price)


def wait_for_db(engine, attempts: int = 30) -> None:
    """Ждём, пока база начнёт принимать соединения (до 30 попыток раз в 2 с)."""
    for attempt in range(1, attempts + 1):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return
        except OperationalError as exc:
            print(f"База недоступна (попытка {attempt}): {exc.orig}", flush=True)
            time.sleep(2)
    raise SystemExit("Не удалось подключиться к базе данных")


def main() -> None:
    # connect_timeout — не ждать одно соединение дольше 5 с
    engine = create_engine(DATABASE_URL, connect_args={"connect_timeout": 5})
    wait_for_db(engine)
    metadata.create_all(engine)                        # таблица и индекс, если их ещё нет
    expected = DAYS * FLIGHTS_PER_DAY
    with engine.begin() as conn:
        count = conn.execute(select(func.count()).select_from(flights)).scalar_one()
    if count == expected:
        print(f"База уже заполнена: {count} рейсов")
        return

    # Загрузка командой COPY — в десятки раз быстрее, чем INSERT по одной строке
    raw = engine.raw_connection()
    try:
        cur = raw.cursor()
        cur.execute("TRUNCATE flights RESTART IDENTITY")
        with cur.copy("COPY flights (carrier, flight_number, origin, destination, "
                      "departure_time, arrival_time, price) FROM STDIN") as copy:
            for row in generate():
                copy.write_row(row)
        raw.commit()
    finally:
        raw.close()
    with engine.begin() as conn:
        conn.exec_driver_sql("ANALYZE flights")
    print(f"Загружено {expected} рейсов за {DAYS} дней с {START_DATE}")


if __name__ == "__main__":
    main()
