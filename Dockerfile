# Imagen única (linux/amd64) para FastAPI y Worker Outbox (DEV, TEST y Google Cloud Run PROD).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY api/ ./api/

RUN adduser --disabled-password --gecos "" appuser \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 8000 8080

# Compatible con DEV (:8000) y Google Cloud Run (inyecta PORT=8080).
# Para ejecutar el Worker Outbox (Cloud Run Job o docker compose), sobrescribir el comando con:
#   python -m api.jobs.process_booking_outbox
CMD ["sh", "-c", "uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
