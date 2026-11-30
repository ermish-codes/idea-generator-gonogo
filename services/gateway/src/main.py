"""FastAPI gateway application for Idea Validator (M2)."""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from services.gateway.src.routes.auth import router as auth_router
from services.gateway.src.routes.metrics import (
    HTTP_REQUEST_DURATION_SECONDS,
    HTTP_REQUESTS_TOTAL,
)
from services.gateway.src.routes.metrics import (
    router as metrics_router,
)
from services.gateway.src.routes.profile import router as profile_router

app = FastAPI(title="Idea Validator Gateway", version="1.0.0")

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
    """Record request count and latency for Prometheus."""
    start = time.perf_counter()
    response = await call_next(request)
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


def _not_implemented(route_name: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail=f"{route_name} is not implemented in M2 (scheduled for M1/M3)",
    )


@app.post("/discover")
async def discover_placeholder() -> None:
    raise _not_implemented("POST /discover")


@app.post("/validate")
async def validate_placeholder() -> None:
    raise _not_implemented("POST /validate")


@app.get("/runs/{run_id}")
async def get_run_placeholder(run_id: str) -> None:
    raise _not_implemented(f"GET /runs/{run_id}")


@app.get("/runs/{run_id}/events")
async def get_run_events_placeholder(run_id: str) -> None:
    raise _not_implemented(f"GET /runs/{run_id}/events")


@app.post("/runs/{run_id}/answer")
async def answer_run_placeholder(run_id: str) -> None:
    raise _not_implemented(f"POST /runs/{run_id}/answer")


@app.post("/runs/{run_id}/approve")
async def approve_run_placeholder(run_id: str) -> None:
    raise _not_implemented(f"POST /runs/{run_id}/approve")


@app.post("/ideas/{idea_id}/challenge")
async def challenge_idea_placeholder(idea_id: str) -> None:
    raise _not_implemented(f"POST /ideas/{idea_id}/challenge")


@app.post("/ideas/{idea_id}/whatif")
async def whatif_idea_placeholder(idea_id: str) -> None:
    raise _not_implemented(f"POST /ideas/{idea_id}/whatif")


@app.get("/ideas")
async def list_ideas_placeholder() -> None:
    raise _not_implemented("GET /ideas")


@app.get("/ideas/{idea_id}/versions")
async def idea_versions_placeholder(idea_id: str) -> None:
    raise _not_implemented(f"GET /ideas/{idea_id}/versions")


@app.get("/compare")
async def compare_placeholder() -> None:
    raise _not_implemented("GET /compare")
