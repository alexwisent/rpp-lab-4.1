"""Настройки notifier из переменных окружения (таблица 4)."""

import os

RABBITMQ_URL = os.environ["RABBITMQ_URL"]
MIN_DELAY_MS = int(os.getenv("MIN_DELAY_MS", "200"))     # задержка «отправки» уведомления
MAX_DELAY_MS = int(os.getenv("MAX_DELAY_MS", "1500"))
# Покупатели, отписавшиеся от уведомлений, через запятую
UNSUBSCRIBED = frozenset(c.strip() for c in os.getenv("UNSUBSCRIBED", "").split(",") if c.strip())
