# Сервис поиска: двухэтапная сборка, как в ЛР1
FROM python:3.11-slim AS builder
WORKDIR /app
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

FROM python:3.11-slim
WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH" PYTHONUNBUFFERED=1 APP_MODULE=app.main_sync
RUN useradd --create-home --uid 1000 appuser
COPY --chown=appuser:appuser app ./app
COPY --chown=appuser:appuser tests ./tests
USER appuser
EXPOSE 8000
# exec — uvicorn становится процессом с PID 1, его удобно искать py-spy
# APP_MODULE выбирает версию: app.main_sync (3.3), app.main_async_naive (4.1), app.main_async (4.2)
CMD ["sh", "-c", "python -m app.seed && exec uvicorn ${APP_MODULE}:app --host 0.0.0.0 --port 8000 --workers 1"]
