FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MEMORY_DB_PATH=/data/k01.sqlite3 \
    MEMORY_LEGACY_JSON_PATH=/data/data.json \
    AGENT_DB_PATH=/data/agent.sqlite3 \
    SESSION_DB_PATH=/data/sessions.sqlite3

WORKDIR /srv/k01

COPY requirements.lock.txt ./
RUN pip install --no-cache-dir --require-hashes --only-binary=:all: -r requirements.lock.txt

COPY backend/ ./backend/
COPY memory/*.py ./memory/
COPY agent/*.py ./agent/
COPY voice/*.py ./voice/
COPY app/ ./app/

RUN useradd --system --uid 10001 --create-home k01 \
    && mkdir -p /data \
    && chown -R k01:k01 /srv/k01 /data

USER k01

EXPOSE 8000

CMD ["sh", "-c", "exec uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
