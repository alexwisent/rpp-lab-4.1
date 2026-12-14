# analytics: многостадийная сборка, запуск от непривилегированного пользователя
FROM python:3.12-slim AS builder
WORKDIR /app
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

FROM python:3.12-slim
WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH" PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 1000 appuser
COPY --chown=appuser:appuser app ./app
USER appuser
EXPOSE 8002
# Прослушивание 0.0.0.0, чтобы порт был доступен из других контейнеров и с хоста
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8002"]
