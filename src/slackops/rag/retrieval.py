"""pgvector similarity search for team routing and duplicate detection.

THE COSINE DISTANCE OPERATOR
-----------------------------
pgvector adds a custom operator `<=>` to PostgreSQL that computes the cosine
distance between two vectors. Lower value = more similar:
  - distance of 0.0 = identical vectors (perfect match)
  - distance of 1.0 = completely unrelated
  - distance of ~0.05–0.2 = strongly related in practice

We convert to similarity = 1 - distance for easier reading (higher = better).

WHY COSINE OVER EUCLIDEAN?
---------------------------
Cosine similarity measures the angle between vectors, not their magnitude.
This makes it robust to differences in text length — a long detailed bug
report and a short one about the same issue will still score high similarity.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from slackops.config import get_settings
from slackops.rag.embeddings import embed_text

logger = logging.getLogger(__name__)
settings = get_settings()


async def search_team_ownership_db(
    session: AsyncSession,
    query: str,
    top_k: int = 3,
) -> list[dict[str, Any]]:
    """Find the engineering teams whose ownership docs best match the query.

    Flow:
    1. Embed the query string with Voyage AI
    2. Run a pgvector cosine similarity search against team_ownership_docs
    3. Return the top_k results with team name, chunk text, and similarity score
    """
    query_embedding = await embed_text(query)

    # The ::vector cast tells pgvector how to interpret our list literal.
    # We pass the embedding as a Python list; SQLAlchemy binds it as a parameter.
    sql = text("""
        SELECT
            team_name,
            chunk_text,
            source_file,
            1 - (embedding <=> CAST(:embedding AS vector)) AS similarity
        FROM team_ownership_docs
        ORDER BY embedding <=> CAST(:embedding AS vector)
        LIMIT :top_k
    """)

    # Format the embedding as a PostgreSQL array literal: [0.1, 0.2, ...]
    embedding_literal = "[" + ",".join(str(x) for x in query_embedding) + "]"

    result = await session.execute(
        sql, {"embedding": embedding_literal, "top_k": top_k}
    )
    rows = result.fetchall()

    matches = [
        {
            "team_name": row.team_name,
            "chunk_text": row.chunk_text,
            "source_file": row.source_file,
            "similarity": round(float(row.similarity), 4),
        }
        for row in rows
    ]

    logger.info(
        "Team ownership search | query_len=%d top_k=%d best_match=%s(%.3f)",
        len(query),
        top_k,
        matches[0]["team_name"] if matches else "none",
        matches[0]["similarity"] if matches else 0.0,
    )
    return matches


async def search_duplicate_tickets_db(
    session: AsyncSession,
    query: str,
) -> list[dict[str, Any]]:
    """Find existing tickets that are semantically similar to the query.

    Only returns results above the duplicate_similarity_threshold (default 0.92).
    A similarity of 0.92+ means the tickets are almost certainly about the
    same issue.
    """
    query_embedding = await embed_text(query)
    embedding_literal = "[" + ",".join(str(x) for x in query_embedding) + "]"
    threshold = settings.duplicate_similarity_threshold

    sql = text("""
        SELECT
            t.id,
            t.jira_ticket_key,
            t.original_message,
            t.assigned_team,
            t.ticket_type,
            t.created_at,
            1 - (te.embedding <=> CAST(:embedding AS vector)) AS similarity
        FROM ticket_embeddings te
        JOIN tickets t ON te.ticket_id = t.id
        WHERE 1 - (te.embedding <=> CAST(:embedding AS vector)) >= :threshold
        ORDER BY te.embedding <=> CAST(:embedding AS vector)
        LIMIT 5
    """)

    result = await session.execute(
        sql,
        {"embedding": embedding_literal, "threshold": threshold},
    )
    rows = result.fetchall()

    duplicates = [
        {
            "ticket_id": str(row.id),
            "jira_ticket_key": row.jira_ticket_key,
            "original_message": row.original_message[:200],  # truncate for display
            "assigned_team": row.assigned_team,
            "ticket_type": row.ticket_type,
            "similarity": round(float(row.similarity), 4),
        }
        for row in rows
    ]

    if duplicates:
        logger.info(
            "Duplicate detection | found %d potential duplicates | best=%.3f",
            len(duplicates),
            duplicates[0]["similarity"],
        )
    return duplicates
