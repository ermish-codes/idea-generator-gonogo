# syntax=docker/dockerfile:1

FROM python:3.12-slim AS builder

WORKDIR /build
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

FROM python:3.12-slim AS runtime

RUN groupadd --gid 10001 appuser && \
    useradd --uid 10001 --gid appuser --shell /bin/false --create-home appuser

WORKDIR /app
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONPATH="/app" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY --from=builder /opt/venv /opt/venv
COPY schemas/ /app/schemas/
COPY services/kb/ /app/services/kb/
COPY jobs/ingestion/ /app/jobs/ingestion/
COPY eval/__init__.py /app/eval/__init__.py
COPY eval/retrieval/ /app/eval/retrieval/
COPY data/snapshot/ /app/data/snapshot/

USER appuser

EXPOSE 8006

CMD ["sh", "-c", "alembic -c services/kb/alembic.ini upgrade head && uvicorn services.kb.src.main:app --host 0.0.0.0 --port 8006"]
