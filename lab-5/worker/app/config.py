"""Настройки worker из переменных окружения (таблица 4)."""

import os

DATABASE_URL = os.environ["DATABASE_URL"]      # postgresql+asyncpg://user:password@postgres:5432/dbname
RABBITMQ_URL = os.environ["RABBITMQ_URL"]      # amqp://user:password@rabbitmq:5672/
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
