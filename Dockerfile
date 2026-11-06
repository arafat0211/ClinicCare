# syntax=docker/dockerfile:1
# ---------- Stage 1: build wheels for every dependency ----------
FROM python:3.11.10-slim AS builder
WORKDIR /build
COPY requirements.txt .
RUN pip wheel --no-cache-dir --wheel-dir /wheels -r requirements.txt

# ---------- Stage 2: small runtime image ----------
FROM python:3.11.10-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CLINIC_DB=/data/clinic.db
WORKDIR /app

# install only the pre-built wheels (no compilers in the final image)
COPY --from=builder /wheels /wheels
RUN pip install --no-cache-dir /wheels/* && rm -rf /wheels

COPY clinic ./clinic

# run as a non-root user; the SQLite file lives on a volume so it survives restarts
RUN useradd --create-home clinic && mkdir -p /data && chown clinic:clinic /data
USER clinic
VOLUME ["/data"]
EXPOSE 5000

HEALTHCHECK --interval=30s --timeout=3s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/health')"

# one worker: SQLite + a shared connection is safest with a single process
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "1", "--threads", "4", "clinic.web:create_app()"]
