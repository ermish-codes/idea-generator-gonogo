"""Unit tests for M4 Scout agents (HN, GitHub, Reddit, M5 routing, failure handling)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from services.scouts.src.client import M5FetchClient, SourceRateLimiter
from services.scouts.src.main import app, main, state


def _mock_m5_handler(fail_hosts: set[str] | None = None):
    fail_hosts = fail_hosts or set()
    recorded_urls: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/fetch", f"Scout must call M5 /fetch, got {req.url}"
        body = json.loads(req.content.decode("utf-8"))
        target = body["url"]
        recorded_urls.append(target)

        for host in fail_hosts:
            if host in target:
                return httpx.Response(502, json={"detail": "upstream down"})

        if "showstories.json" in target:
            return httpx.Response(200, json={"text": "[101]", "sanitised": False})
        if "askstories.json" in target:
            return httpx.Response(200, json={"text": "[102]", "sanitised": False})
        if "item/101.json" in target:
            return httpx.Response(
                200,
                json={
                    "text": json.dumps(
                        {
                            "id": 101,
                            "title": "Show HN: Fast SQLite CI runner",
                            "text": "Runs pytest migrations locally",
                            "time": 1760000000,
                            "url": "https://example.org/sqlite-ci",
                        }
                    ),
                    "sanitised": False,
                },
            )
        if "item/102.json" in target:
            return httpx.Response(
                200,
                json={
                    "text": json.dumps(
                        {
                            "id": 102,
                            "title": "Ask HN: Why is Kubernetes RBAC debugging so painful?",
                            "text": "Takes hours to trace role bindings",
                            "time": 1760001000,
                        }
                    ),
                    "sanitised": False,
                },
            )
        if "api.github.com" in target:
            return httpx.Response(
                200,
                json={
                    "text": json.dumps(
                        {
                            "items": [
                                {
                                    "full_name": "acme/netpol-sim",
                                    "html_url": "https://github.com/acme/netpol-sim",
                                    "description": "Simulate Kubernetes NetworkPolicy rules locally",
                                    "stargazers_count": 320,
                                    "language": "Python",
                                    "topics": ["kubernetes", "security"],
                                    "created_at": "2026-04-01T00:00:00Z",
                                }
                            ]
                        }
                    ),
                    "sanitised": False,
                },
            )
        if "www.reddit.com" in target:
            return httpx.Response(
                200,
                json={
                    "text": json.dumps(
                        {
                            "data": {
                                "children": [
                                    {
                                        "data": {
                                            "title": "Freelance invoicing still breaks on multi-currency tax",
                                            "permalink": "/r/SaaS/comments/abc123/invoicing/",
                                            "selftext": "Every month I fix VAT export spreadsheets manually.",
                                            "created_utc": 1761000000,
                                        }
                                    }
                                ]
                            }
                        }
                    ),
                    "sanitised": False,
                },
            )
        if "dev.to/api/articles" in target:
            return httpx.Response(
                200,
                json={
                    "text": json.dumps(
                        [
                            {
                                "title": "ShowDev: Automated DB drift checker",
                                "url": "https://dev.to/acme/db-drift",
                                "description": "Catch breaking migrations before deploy",
                                "tag_list": ["showdev", "postgres", "devtools"],
                                "published_at": "2026-04-05T10:00:00Z",
                            }
                        ]
                    ),
                    "sanitised": False,
                },
            )
        if "api.stackexchange.com" in target:
            return httpx.Response(
                200,
                json={
                    "text": json.dumps(
                        {
                            "items": [
                                {
                                    "title": "Why do pytest async fixtures leak event loops?",
                                    "link": "https://stackoverflow.com/questions/999999",
                                    "tags": ["python", "pytest"],
                                    "score": 48,
                                    "creation_date": 1762000000,
                                }
                            ]
                        }
                    ),
                    "sanitised": False,
                },
            )
        return httpx.Response(404, json={"detail": "not mocked"})

    return handler, recorded_urls


def test_health_ready_metrics() -> None:
    client = TestClient(app)
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").json() == {"status": "ready"}
    assert "scouts_runs_total" in client.get("/metrics").text


def test_scout_all_sources_via_m5() -> None:
    handler, recorded = _mock_m5_handler()
    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    state.fetcher = M5FetchClient(
        tools_url="http://m5-tools:8005",
        http_client=mock_http,
        rate_limiter=SourceRateLimiter({"hackernews": 0.0, "github": 0.0, "reddit": 0.0}),
        max_retries=0,
    )
    client = TestClient(app)
    resp = client.post("/scout", json={"source": "all", "limit": 9})
    assert resp.status_code == 200
    body = resp.json()
    assert body["errors"] == []
    assert body["fetched"] >= 4
    sources = {c["source"] for c in body["cards"]}
    assert sources == {"hackernews", "github", "reddit"}
    assert any("firebaseio" in u for u in recorded)
    assert any("api.github.com" in u for u in recorded)
    assert any("reddit.com" in u for u in recorded)


def test_scout_source_failure_graceful_partial() -> None:
    handler, _ = _mock_m5_handler(fail_hosts={"api.github.com"})
    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    state.fetcher = M5FetchClient(
        tools_url="http://m5-tools:8005",
        http_client=mock_http,
        rate_limiter=SourceRateLimiter({"hackernews": 0.0, "github": 0.0, "reddit": 0.0}),
        max_retries=0,
    )
    client = TestClient(app)
    resp = client.post("/scout", json={"source": "all", "limit": 9})
    assert resp.status_code == 200
    body = resp.json()
    assert body["fetched"] >= 3
    assert any("github" in e for e in body["errors"])


def test_scout_invalid_source_returns_400() -> None:
    client = TestClient(app)
    resp = client.post("/scout", json={"source": "unknown_site", "limit": 5})
    assert resp.status_code == 400


def test_devto_stackexchange_and_cron_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    handler, recorded = _mock_m5_handler()
    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    state.fetcher = M5FetchClient(
        tools_url="http://m5-tools:8005",
        http_client=mock_http,
        rate_limiter=SourceRateLimiter({"devto": 0.0, "stackexchange": 0.0}),
        max_retries=0,
    )
    client = TestClient(app)

    r_dev = client.post("/scout", json={"source": "devto", "query": "postgres", "limit": 2})
    assert r_dev.status_code == 200
    dev_body = r_dev.json()
    assert dev_body["cards"][0]["source"] == "devto"
    assert dev_body["sources"] == ["devto"]
    assert dev_body["collected_at"]
    assert dev_body["duration_ms"] >= 0.0
    assert dev_body["fetched"] == len(dev_body["cards"])

    r_se = client.post("/scout", json={"source": "stackexchange", "query": "pytest", "limit": 2})
    assert r_se.status_code == 200
    assert r_se.json()["cards"][0]["source"] == "stackexchange"
    assert any("dev.to/api/articles" in u for u in recorded)
    assert any("api.stackexchange.com" in u for u in recorded)

    out_file = tmp_path / "cron_cards.jsonl"
    monkeypatch.setenv("TOOLS_SERVICE_URL", "http://m5-tools:8005")
    exit_code = main(["--source", "devto", "--limit", "2", "--out", str(out_file)])
    assert exit_code == 0
    lines = out_file.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["source"] == "devto"


def test_m5_client_env_precedence_and_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TOOLS_SERVICE_URL", "http://tools:8005/")
    monkeypatch.setenv("TOOLS_URL", "http://fallback:8005")
    attempts = {"n": 0}

    def retry_handler(_req: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        if attempts["n"] < 2:
            return httpx.Response(429, json={"detail": "rate limited"})
        return httpx.Response(200, json={"text": "ok", "sanitised": False})

    c = M5FetchClient(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(retry_handler)),
        rate_limiter=SourceRateLimiter({"devto": 0.0}),
        max_retries=2,
    )
    assert c.tools_url == "http://tools:8005"

    import asyncio

    res = asyncio.run(c.fetch("https://dev.to/api/articles", source="devto"))
    assert res["text"] == "ok"
    assert attempts["n"] == 2

    def fail_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(502, json={"detail": "down"})

    c_fail = M5FetchClient(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(fail_handler)),
        rate_limiter=SourceRateLimiter({"devto": 0.0}),
        max_retries=1,
    )
    with pytest.raises(RuntimeError, match="M5 fetch failed"):
        asyncio.run(c_fail.fetch("https://dev.to/api/articles", source="devto"))
    _: Any = None
