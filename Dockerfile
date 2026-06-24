# ─────────────────────────────────────────────────────────────────────────────
# GHG Carbon Emissions Platform — Dockerfile
# ─────────────────────────────────────────────────────────────────────────────
FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --retries=3 \
  CMD curl -f http://localhost:8000/health || exit 1

# Database is seeded automatically on first startup via init_db()
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
