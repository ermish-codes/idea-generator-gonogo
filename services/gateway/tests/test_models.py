"""Tests for SQLAlchemy ORM models and CHECK constraints."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import Engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from services.gateway.src.db.models import (
    Idea,
    IdeaVersion,
    User,
    VerdictRecord,
)


def test_all_tables_createable(sqlite_engine: Engine) -> None:
    inspector = inspect(sqlite_engine)
    table_names = set(inspector.get_table_names())
    expected = {
        "users",
        "profiles",
        "ideas",
        "idea_versions",
        "verdicts",
        "dimension_scores",
        "approvals",
        "traces_index",
        "conversations",
    }
    assert expected.issubset(table_names)


def test_verdict_check_constraint_rejects_bad_value(sqlite_engine: Engine) -> None:
    with Session(sqlite_engine) as session:
        user = User(id=uuid.uuid4(), email="chk@example.com", hash="hashed")
        session.add(user)
        session.flush()

        idea = Idea(id=uuid.uuid4(), user_id=user.id, title="Test Idea", source="own")
        session.add(idea)
        session.flush()

        idea_ver = IdeaVersion(
            id=uuid.uuid4(), idea_id=idea.id, version=1, text="Idea text"
        )
        session.add(idea_ver)
        session.flush()

        bad_verdict = VerdictRecord(
            id=uuid.uuid4(),
            version_id=idea_ver.id,
            run_id="run_bad",
            verdict="MAYBE",  # violates ck_verdicts_verdict
            stability="STABLE",
            score=55.0,
            confidence=0.8,
            payload={},
        )
        session.add(bad_verdict)
        with pytest.raises(IntegrityError):
            session.flush()
