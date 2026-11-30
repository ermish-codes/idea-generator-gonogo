"""Tests for password hashing, JWT utilities, and /auth endpoints."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.gateway.src.auth.security import (
    JWTError,
    create_token,
    hash_password,
    verify_password,
    verify_token,
)


def test_hash_verify_roundtrip() -> None:
    hashed = hash_password("supersecret123")
    assert hashed != "supersecret123"
    assert verify_password("supersecret123", hashed) is True


def test_verify_wrong_password_returns_false() -> None:
    hashed = hash_password("supersecret123")
    assert verify_password("wrongpassword", hashed) is False


def test_create_and_verify_token() -> None:
    token = create_token("user-123", "alice@example.com")
    payload = verify_token(token)
    assert payload["sub"] == "user-123"
    assert payload["email"] == "alice@example.com"


def test_verify_expired_token_raises() -> None:
    expired = create_token("user-123", "alice@example.com", expires_minutes=-5)
    with pytest.raises(JWTError):
        verify_token(expired)


def test_register_creates_user_and_returns_token(client: TestClient) -> None:
    resp = client.post(
        "/auth/register",
        json={"email": "Alice@Example.com", "password": "password123"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["email"] == "alice@example.com"
    assert data["user_id"]
    payload = verify_token(data["token"])
    assert payload["sub"] == data["user_id"]


def test_register_duplicate_email_returns_409(client: TestClient) -> None:
    client.post(
        "/auth/register",
        json={"email": "dup@example.com", "password": "password123"},
    )
    resp = client.post(
        "/auth/register",
        json={"email": "DUP@example.com", "password": "password123"},
    )
    assert resp.status_code == 409


def test_register_short_password_returns_422(client: TestClient) -> None:
    resp = client.post(
        "/auth/register",
        json={"email": "short@example.com", "password": "short"},
    )
    assert resp.status_code == 422


def test_login_correct_password_returns_token(client: TestClient) -> None:
    client.post(
        "/auth/register",
        json={"email": "bob@example.com", "password": "password123"},
    )
    resp = client.post(
        "/auth/login",
        json={"email": "bob@example.com", "password": "password123"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["email"] == "bob@example.com"
    assert verify_token(data["token"])["sub"] == data["user_id"]


def test_login_wrong_password_returns_401(client: TestClient) -> None:
    client.post(
        "/auth/register",
        json={"email": "carol@example.com", "password": "password123"},
    )
    resp = client.post(
        "/auth/login",
        json={"email": "carol@example.com", "password": "wrongpassword"},
    )
    assert resp.status_code == 401


def test_login_unknown_email_returns_401(client: TestClient) -> None:
    resp = client.post(
        "/auth/login",
        json={"email": "nobody@example.com", "password": "password123"},
    )
    assert resp.status_code == 401
