# Балансировщик нагрузки ЛР7 (Round Robin + проверка /health каждые 5 секунд).
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN useradd --create-home --uid 1000 appuser
COPY --chown=appuser:appuser balancer.py .
USER appuser
EXPOSE 8000
CMD ["python", "balancer.py"]
