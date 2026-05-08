from __future__ import annotations

import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.sql import func


class Base(DeclarativeBase):
    pass


class Ticket(Base):
    """Audit trail for every ticket the agent processes."""

    __tablename__ = "tickets"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    slack_message_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    slack_channel: Mapped[str] = mapped_column(String(255), nullable=False)
    slack_user: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    original_message: Mapped[str] = mapped_column(Text, nullable=False)
    jira_ticket_key: Mapped[str | None] = mapped_column(String(100))
    jira_project: Mapped[str | None] = mapped_column(String(100))
    assigned_team: Mapped[str | None] = mapped_column(String(100))
    ticket_type: Mapped[str | None] = mapped_column(String(50))
    # Full agent trace stored as JSON — great for debugging and evals
    agent_trace: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class TeamOwnershipDoc(Base):
    """Chunks of team ownership docs with their Voyage AI embeddings.

    Used by the RAG pipeline to route tickets to the correct engineering team.
    Each row is one semantic chunk (e.g. one section of a markdown doc).
    """

    __tablename__ = "team_ownership_docs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    team_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    chunk_text: Mapped[str] = mapped_column(Text, nullable=False)
    # vector(1024) matches Voyage AI voyage-3 output dimensionality
    embedding: Mapped[list[float]] = mapped_column(Vector(1024))
    source_file: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class TicketEmbedding(Base):
    """Voyage AI embedding of each processed ticket, used for duplicate detection."""

    __tablename__ = "ticket_embeddings"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    ticket_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tickets.id"), nullable=False
    )
    embedding: Mapped[list[float]] = mapped_column(Vector(1024))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class RateLimit(Base):
    """Simple per-user rate limiting stored in the DB.

    Counts how many tickets a Slack user has created in a rolling window.
    """

    __tablename__ = "rate_limits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slack_user: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    window_start: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
