"""FastAPI gateway application for Idea Validator (M1 + M2)."""

from __future__ import annotations

import os
import sys
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from services.gateway.src.clients.orchestrator_client import OrchestratorClient
from services.gateway.src.middleware.rate_limit import check_ip_rate_limit
from services.gateway.src.routes.auth import router as auth_router
from services.gateway.src.routes.ideas import router as ideas_router
from services.gateway.src.routes.metrics import (
    HTTP_REQUEST_DURATION_SECONDS,
    HTTP_REQUESTS_TOTAL,
)
from services.gateway.src.routes.metrics import (
    router as metrics_router,
)
from services.gateway.src.routes.profile import router as profile_router
from services.gateway.src.routes.runs import router as runs_router


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Initialize and tear down shared OrchestratorClient singleton."""
    orch_url = os.getenv("ORCHESTRATOR_URL", "").strip()
    if not orch_url:
        raise RuntimeError("ORCHESTRATOR_URL environment variable is required")
    client = OrchestratorClient(orch_url)
    application.state.orchestrator = client
    try:
        yield
    finally:
        await client.close()


app = FastAPI(title="Idea Validator Gateway", version="1.0.0", lifespan=lifespan)

_DEV_ALLOW_ALL = os.getenv("CORS_ALLOW_ALL", "true").lower() in ("1", "true", "yes")
_ALLOWED_ORIGINS = (
    ["*"]
    if _DEV_ALLOW_ALL
    else [
        "http://localhost:3000",
        "http://localhost:5173",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:5173",
    ]
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def prometheus_http_middleware(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """Apply fallback IP rate limiting and record Prometheus HTTP metrics."""
    start = time.perf_counter()
    try:
        await check_ip_rate_limit(request)
        response = await call_next(request)
    except HTTPException as exc:
        response = JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
    elapsed = time.perf_counter() - start
    path = request.url.path
    HTTP_REQUESTS_TOTAL.labels(
        method=request.method,
        path=path,
        status=str(response.status_code),
    ).inc()
    HTTP_REQUEST_DURATION_SECONDS.labels(
        method=request.method,
        path=path,
    ).observe(elapsed)
    return response


app.include_router(auth_router)
app.include_router(profile_router)
app.include_router(metrics_router)
app.include_router(runs_router, prefix="", tags=["runs"])
app.include_router(ideas_router, prefix="", tags=["ideas"])
