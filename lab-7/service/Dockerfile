# Экземпляр сервиса ЛР7. INSTANCE_ID и PORT задаются переменными окружения.
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN useradd --create-home --uid 1000 appuser
COPY --chown=appuser:appuser app.py .
USER appuser
CMD ["python", "app.py"]
