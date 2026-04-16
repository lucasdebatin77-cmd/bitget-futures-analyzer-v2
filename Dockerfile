FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN apt-get update \
 && apt-get install -y --no-install-recommends gcc g++ curl \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Non-root user
RUN groupadd --system --gid 1000 analyzer \
 && useradd  --system --uid 1000 --gid analyzer --home /app --shell /usr/sbin/nologin analyzer

COPY --chown=analyzer:analyzer . .

RUN mkdir -p signals logs dashboard config data \
 && chown -R analyzer:analyzer signals logs dashboard config data

USER analyzer

EXPOSE 8080 9090

HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD curl -fsS http://localhost:8080/health || exit 1

CMD ["python", "-m", "src.analyzer"]
