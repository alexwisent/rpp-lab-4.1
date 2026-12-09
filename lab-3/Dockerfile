# Стадия 1: сборка зависимостей (как в ЛР1)
FROM python:3.11-slim AS builder

WORKDIR /app

# Создаём виртуальное окружение
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Сначала копируем только requirements.txt и ставим зависимости (кэш слоёв)
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt


# Стадия 2: финальный образ
FROM python:3.11-slim

WORKDIR /app

# Копируем готовое виртуальное окружение из стадии сборки
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1

# ЛР3: непривилегированный пользователь — приложение работает не от root
RUN useradd --create-home --uid 1000 appuser

# Копируем код приложения
COPY --chown=appuser:appuser . .

USER appuser

EXPOSE 8000

# Проверка готовности по GET /health
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
    CMD ["python", "healthcheck.py"]

# gunicorn с одним рабочим процессом; порт и уровень логов — в gunicorn.conf.py
CMD ["gunicorn", "-c", "gunicorn.conf.py", "wsgi:app"]
