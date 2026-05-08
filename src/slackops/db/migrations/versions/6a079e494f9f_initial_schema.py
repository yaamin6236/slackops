"""initial_schema

Revision ID: 6a079e494f9f
Revises:
Create Date: 2026-05-07
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = "6a079e494f9f"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

EMBEDDING_DIM = 1024


def upgrade() -> None:
    # pgvector extension must exist before any vector column is created
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "tickets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("slack_message_id", sa.String(255), nullable=False),
        sa.Column("slack_channel", sa.String(255), nullable=False),
        sa.Column("slack_user", sa.String(255), nullable=False),
        sa.Column("original_message", sa.Text, nullable=False),
        sa.Column("jira_ticket_key", sa.String(100), nullable=True),
        sa.Column("jira_project", sa.String(100), nullable=True),
        sa.Column("assigned_team", sa.String(100), nullable=True),
        sa.Column("ticket_type", sa.String(50), nullable=True),
        sa.Column("agent_trace", postgresql.JSONB, nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_tickets_slack_message_id", "tickets", ["slack_message_id"])
    op.create_index("ix_tickets_slack_user", "tickets", ["slack_user"])

    op.create_table(
        "team_ownership_docs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("team_name", sa.String(100), nullable=False),
        sa.Column("chunk_text", sa.Text, nullable=False),
        sa.Column("embedding", Vector(EMBEDDING_DIM), nullable=True),
        sa.Column("source_file", sa.String(500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_team_ownership_docs_team_name", "team_ownership_docs", ["team_name"])
    # IVFFlat index for fast approximate nearest-neighbour search.
    # lists=100 is a safe default for tables up to ~1M rows; needs at least
    # lists * 3 rows to be populated before it's worth building in production.
    op.execute(
        "CREATE INDEX ix_team_ownership_docs_embedding "
        "ON team_ownership_docs USING ivfflat (embedding vector_cosine_ops) "
        "WITH (lists = 100)"
    )

    op.create_table(
        "ticket_embeddings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "ticket_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tickets.id"),
            nullable=False,
        ),
        sa.Column("embedding", Vector(EMBEDDING_DIM), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.execute(
        "CREATE INDEX ix_ticket_embeddings_embedding "
        "ON ticket_embeddings USING ivfflat (embedding vector_cosine_ops) "
        "WITH (lists = 100)"
    )

    op.create_table(
        "rate_limits",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("slack_user", sa.String(255), nullable=False),
        sa.Column(
            "window_start",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("count", sa.Integer, default=1, nullable=False),
    )
    op.create_index("ix_rate_limits_slack_user", "rate_limits", ["slack_user"])


def downgrade() -> None:
    op.drop_table("rate_limits")
    op.drop_table("ticket_embeddings")
    op.drop_table("team_ownership_docs")
    op.drop_table("tickets")
    op.execute("DROP EXTENSION IF EXISTS vector")
