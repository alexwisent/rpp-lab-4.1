"""Экземпляр сервиса (разделы II, IV, V).

Переменные окружения:
  INSTANCE_ID      идентификатор экземпляра (например, service-1)
  PORT             порт HTTP (5001, 5002, 5003)
  COUNTER_STORAGE  memory — счётчик в памяти процесса (раздел II, IV.1),
                   db — счётчик в таблице counters PostgreSQL (раздел IV.2)
  DATABASE_URL     postgresql://user:password@host:5432/db
  JOB_ENABLED      1 — запускать периодическую задачу (раздел V)
  JOB_INTERVAL     период задачи, секунд (10)
  JOB_LOCK_KEY     ключ рекомендательной блокировки, одинаковый у всех экземпляров
"""
import logging
import os
import threading
import time

import psycopg
from flask import Flask, jsonify

INSTANCE_ID = os.getenv("INSTANCE_ID", "service-1")
PORT = int(os.getenv("PORT", "5001"))
COUNTER_STORAGE = os.getenv("COUNTER_STORAGE", "db")
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://lab7:lab7@localhost:5432/lab7")
JOB_ENABLED = os.getenv("JOB_ENABLED", "1") == "1"
JOB_INTERVAL = int(os.getenv("JOB_INTERVAL", "10"))
JOB_LOCK_KEY = int(os.getenv("JOB_LOCK_KEY", "7001"))
INIT_LOCK_KEY = 7000  # сериализует создание таблиц при одновременном старте экземпляров

logging.basicConfig(
    level=logging.INFO,
    format=f"%(asctime)s [{INSTANCE_ID}] %(levelname)s %(message)s",
)
log = logging.getLogger("service")

app = Flask(__name__)
app.json.ensure_ascii = False  # русский текст в ответах без \u-экранирования


# --- хранение счётчика ------------------------------------------------------------


def connect() -> psycopg.Connection:
    return psycopg.connect(DATABASE_URL, connect_timeout=3)


class MemoryCounter:
    """Счётчик в переменной процесса: у каждого экземпляра своё значение."""

    def __init__(self) -> None:
        self.value = 0
        self._lock = threading.Lock()

    def increment(self) -> int:
        with self._lock:
            self.value += 1
            return self.value

    def get(self) -> int:
        return self.value


class DbCounter:
    """Счётчик в таблице counters: значение общее для всех экземпляров."""

    def increment(self) -> int:
        with connect() as conn:
            row = conn.execute(
                "UPDATE counters SET value = value + 1 WHERE name = 'visits' RETURNING value"
            ).fetchone()
            return row[0]

    def get(self) -> int:
        with connect() as conn:
            return conn.execute("SELECT value FROM counters WHERE name = 'visits'").fetchone()[0]


def init_db(retries: int = 30) -> None:
    """Создаёт таблицы counters и job_runs; ждёт готовности PostgreSQL."""
    for attempt in range(1, retries + 1):
        try:
            with connect() as conn, conn.transaction():
                conn.execute("SELECT pg_advisory_xact_lock(%s)", (INIT_LOCK_KEY,))
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS counters (
                           name  TEXT PRIMARY KEY,
                           value BIGINT NOT NULL DEFAULT 0)"""
                )
                conn.execute(
                    "INSERT INTO counters (name, value) VALUES ('visits', 0) "
                    "ON CONFLICT (name) DO NOTHING"
                )
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS job_runs (
                           id          BIGSERIAL PRIMARY KEY,
                           slot        TIMESTAMPTZ NOT NULL UNIQUE,
                           instance_id TEXT NOT NULL,
                           started_at  TIMESTAMPTZ NOT NULL DEFAULT now())"""
                )
            return
        except psycopg.OperationalError as exc:
            log.warning("PostgreSQL недоступен (попытка %d/%d): %s", attempt, retries, exc)
            time.sleep(1)
    raise RuntimeError("Не удалось подключиться к PostgreSQL")


counter = MemoryCounter() if COUNTER_STORAGE == "memory" else DbCounter()


# --- эндпоинты --------------------------------------------------------------------


@app.get("/health")
def health():
    return jsonify(status="ok", instance_id=INSTANCE_ID)


@app.get("/process")
def process():
    return jsonify(instance_id=INSTANCE_ID)


@app.post("/visits")
def add_visit():
    return jsonify(visits=counter.increment(), instance_id=INSTANCE_ID)


@app.get("/visits")
def get_visits():
    return jsonify(visits=counter.get(), instance_id=INSTANCE_ID, storage=COUNTER_STORAGE)


# --- периодическая задача (раздел V) ----------------------------------------------


def current_slot(now: float | None = None) -> int:
    """Время начала текущего интервала JOB_INTERVAL секунд (Unix-время)."""
    now = time.time() if now is None else now
    return int(now) // JOB_INTERVAL * JOB_INTERVAL


def do_job(slot: int) -> None:
    """Полезная работа задачи. Здесь — запись в журнал и короткая пауза."""
    log.info("Задача выполняется: слот %s", time.strftime("%H:%M:%S", time.localtime(slot)))
    time.sleep(0.2)


def run_job_once(conn: psycopg.Connection, slot: int | None = None) -> str:
    """Один запуск задачи в одной транзакции. Возвращает skipped / done / executed."""
    slot = current_slot() if slot is None else slot
    with conn.transaction():
        locked = conn.execute(
            "SELECT pg_try_advisory_xact_lock(%s)", (JOB_LOCK_KEY,)
        ).fetchone()[0]
        if not locked:
            log.info("Блокировка %s занята другим экземпляром — запуск пропущен", JOB_LOCK_KEY)
            return "skipped"
        exists = conn.execute(
            "SELECT instance_id FROM job_runs WHERE slot = to_timestamp(%s)", (slot,)
        ).fetchone()
        if exists:
            log.info("Задача в этом интервале уже выполнена экземпляром %s — пропуск", exists[0])
            return "done"
        do_job(slot)
        conn.execute(
            "INSERT INTO job_runs (slot, instance_id) VALUES (to_timestamp(%s), %s)",
            (slot, INSTANCE_ID),
        )
        return "executed"
    # блокировка уровня транзакции снимается при COMMIT / ROLLBACK


def job_loop(stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            with connect() as conn:
                run_job_once(conn)
        except Exception:
            log.exception("Ошибка периодической задачи")
        # ждём начала следующего интервала
        stop.wait(current_slot() + JOB_INTERVAL - time.time() + 0.01)


def start_job(stop: threading.Event | None = None) -> threading.Thread:
    thread = threading.Thread(
        target=job_loop, args=(stop or threading.Event(),), daemon=True, name="job"
    )
    thread.start()
    return thread


if __name__ == "__main__":
    if COUNTER_STORAGE == "db" or JOB_ENABLED:
        init_db()
    if JOB_ENABLED:
        start_job()
    log.info("Экземпляр %s запущен на порту %d, счётчик: %s", INSTANCE_ID, PORT, COUNTER_STORAGE)
    app.run(host="0.0.0.0", port=PORT, debug=False, threaded=True)
