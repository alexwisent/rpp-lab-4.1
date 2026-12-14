"""Настройки api из переменных окружения (таблица 4)."""

import os

DATABASE_URL = os.environ["DATABASE_URL"]
RABBITMQ_URL = os.environ["RABBITMQ_URL"]
PUBLISH_TIMEOUT_S = float(os.getenv("PUBLISH_TIMEOUT_S", "5"))   # ожидание подтверждения брокера
