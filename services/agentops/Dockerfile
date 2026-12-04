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
    PYTHONUNBUFFERED=1 \
    TRACE_DIR="/app/traces"

COPY --from=builder /opt/venv /opt/venv
COPY schemas/ /app/schemas/
COPY config/ /app/config/
COPY services/agentops/src/ /app/src/

RUN mkdir -p /app/traces && chown -R appuser:appuser /app/traces

VOLUME ["/app/traces"]
USER appuser

EXPOSE 8013

CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8013"]
