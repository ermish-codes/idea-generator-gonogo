"""Initial Knowledge Base & Niche Analyst tables (M6, M7).

Revision ID: 0001_kb_tables
Revises:
Create Date: 2026-12-01 15:55:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_kb_tables"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "cards",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("one_liner", sa.Text(), nullable=False),
        sa.Column("problem", sa.Text(), nullable=False),
        sa.Column("customer", sa.Text(), nullable=False),
        sa.Column("niche", sa.String(length=80), nullable=False),
        sa.Column(
            "niche_tags",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("stage", sa.String(length=20), server_default=sa.text("'unknown'"), nullable=False),
        sa.Column("funding_usd", sa.Integer(), nullable=True),
        sa.Column("source", sa.String(length=40), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("published_at", sa.Date(), nullable=True),
        sa.Column("fetched_at", sa.Date(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("url"),
    )
    op.create_index("ix_cards_niche", "cards", ["niche"])
    op.create_index("ix_cards_source", "cards", ["source"])
    op.create_index("ix_cards_published_at", "cards", ["published_at"])
    op.create_index("ix_cards_fetched_at", "cards", ["fetched_at"])

    op.create_table(
        "card_sources",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("card_id", sa.String(length=40), nullable=False),
        sa.Column("platform", sa.String(length=40), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("fetched_at", sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(["card_id"], ["cards.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_card_sources_card_id", "card_sources", ["card_id"])

    op.create_table(
        "card_chunks",
        sa.Column("chunk_id", sa.String(length=64), nullable=False),
        sa.Column("card_id", sa.String(length=40), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("quote", sa.Text(), nullable=False),
        sa.Column("source", sa.String(length=40), nullable=False),
        sa.Column("niche", sa.String(length=80), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("published_at", sa.Date(), nullable=True),
        sa.Column("retrieved_at", sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(["card_id"], ["cards.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("chunk_id"),
    )
    op.create_index("ix_card_chunks_card_id", "card_chunks", ["card_id"])
    op.create_index("ix_card_chunks_source", "card_chunks", ["source"])
    op.create_index("ix_card_chunks_niche", "card_chunks", ["niche"])

    op.create_table(
        "niches",
        sa.Column("id", sa.String(length=60), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("size", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("trend_slope", sa.Float(), server_default=sa.text("0"), nullable=False),
        sa.Column("trend_label", sa.String(length=20), server_default=sa.text("'flat'"), nullable=False),
        sa.Column(
            "top_tags",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "niche_stats",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("niche_id", sa.String(length=60), nullable=False),
        sa.Column("month", sa.String(length=7), nullable=False),
        sa.Column("launches", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("mentions", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.ForeignKeyConstraint(["niche_id"], ["niches.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_niche_stats_niche_id", "niche_stats", ["niche_id"])
    op.create_index("ix_niche_stats_month", "niche_stats", ["month"])

    op.create_table(
        "ingestion_runs",
        sa.Column("run_id", sa.String(length=60), nullable=False),
        sa.Column("source", sa.String(length=40), nullable=False),
        sa.Column("added", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("dropped", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("status", sa.String(length=20), server_default=sa.text("'completed'"), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("run_id"),
    )


def downgrade() -> None:
    op.drop_table("ingestion_runs")
    op.drop_index("ix_niche_stats_month", table_name="niche_stats")
    op.drop_index("ix_niche_stats_niche_id", table_name="niche_stats")
    op.drop_table("niche_stats")
    op.drop_table("niches")
    op.drop_index("ix_card_chunks_niche", table_name="card_chunks")
    op.drop_index("ix_card_chunks_source", table_name="card_chunks")
    op.drop_index("ix_card_chunks_card_id", table_name="card_chunks")
    op.drop_table("card_chunks")
    op.drop_index("ix_card_sources_card_id", table_name="card_sources")
    op.drop_table("card_sources")
    op.drop_index("ix_cards_fetched_at", table_name="cards")
    op.drop_index("ix_cards_published_at", table_name="cards")
    op.drop_index("ix_cards_source", table_name="cards")
    op.drop_index("ix_cards_niche", table_name="cards")
    op.drop_table("cards")
