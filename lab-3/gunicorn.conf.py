"""Настройки gunicorn. Порт и уровень логирования — из переменных окружения."""

import os

bind = f"0.0.0.0:{os.getenv('PORT', '8000')}"
workers = 1                      # один процесс: данные хранятся в памяти этого процесса
loglevel = os.getenv("LOG_LEVEL", "info").lower()
accesslog = "-"                  # журнал запросов — в stdout (видно в docker compose logs)
