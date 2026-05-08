"""Ingest team ownership docs into the pgvector knowledge base.

INGESTION PIPELINE
------------------
1. Read a markdown file for each engineering team
2. Split it into semantic chunks (one chunk per ## section)
3. Embed each chunk using Voyage AI
4. Store (team_name, chunk_text, embedding) rows in the team_ownership_docs table

This script runs once (or whenever team docs change). The stored embeddings
are then queried at runtime by the search_team_ownership tool.

CHUNKING STRATEGY
-----------------
We split on ## headings because each section is a self-contained topic
(e.g. "## Services Owned", "## On-call Contacts"). This gives us chunks
that are semantically coherent — better retrieval than arbitrary character splits.
"""

from __future__ import annotations

import logging
import re
import uuid
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from slackops.db.models import TeamOwnershipDoc
from slackops.rag.embeddings import embed_batch

logger = logging.getLogger(__name__)


def chunk_markdown(text: str, source_file: str) -> list[dict[str, str]]:
    """Split a markdown doc into chunks on ## headings.

    Returns a list of dicts with 'text' and 'source_file' keys.
    """
    # Split on lines that start with "## " (second-level headings)
    sections = re.split(r"(?m)^## ", text)

    chunks = []
    for section in sections:
        section = section.strip()
        if not section:
            continue
        # Re-prepend the ## that was consumed by the split
        chunk_text = "## " + section if not section.startswith("#") else section
        # Skip very short chunks — they're usually just headings with no content
        if len(chunk_text) < 50:
            continue
        chunks.append({"text": chunk_text, "source_file": source_file})

    return chunks


async def ingest_team_doc(
    session: AsyncSession,
    team_name: str,
    file_path: Path,
) -> int:
    """Ingest a single team ownership doc. Returns the number of chunks stored."""
    text = file_path.read_text(encoding="utf-8")
    chunks = chunk_markdown(text, str(file_path))

    if not chunks:
        logger.warning("No chunks extracted from %s", file_path)
        return 0

    logger.info("Ingesting %d chunks for team '%s' from %s", len(chunks), team_name, file_path)

    # Embed all chunks in one batch API call
    texts = [c["text"] for c in chunks]
    embeddings = await embed_batch(texts)

    # Insert rows
    rows = [
        TeamOwnershipDoc(
            id=uuid.uuid4(),
            team_name=team_name,
            chunk_text=chunk["text"],
            embedding=embedding,
            source_file=chunk["source_file"],
        )
        for chunk, embedding in zip(chunks, embeddings)
    ]
    session.add_all(rows)
    await session.commit()

    logger.info("Stored %d embedding chunks for team '%s'", len(rows), team_name)
    return len(rows)


async def ingest_all_docs(session: AsyncSession, docs_dir: Path) -> dict[str, int]:
    """Ingest all team ownership docs from a directory.

    Expects files named <team_name>.md (e.g. backend_team.md → team "backend_team").
    Returns a dict of {team_name: chunks_stored}.
    """
    import asyncio

    results: dict[str, int] = {}
    md_files = sorted(docs_dir.glob("*.md"))
    for i, md_file in enumerate(md_files):
        team_name = md_file.stem
        count = await ingest_team_doc(session, team_name, md_file)
        results[team_name] = count
        # Voyage free tier allows 3 RPM — 22s gap keeps us safely under 3 calls/min
        if i < len(md_files) - 1:
            logger.info("Rate limit pause (22s)...")
            await asyncio.sleep(22)
    return results
