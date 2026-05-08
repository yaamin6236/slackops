"""One-shot script to ingest team ownership docs into pgvector.

Run this once after setting up the database, and again whenever team docs change.

Usage:
    uv run python scripts/ingest_docs.py

What it does:
1. Connects to the PostgreSQL database
2. Clears any existing team_ownership_docs rows (full re-index)
3. Reads each *.md file from docs/team_ownership/
4. Chunks each doc by ## section headings
5. Embeds each chunk using Voyage AI
6. Stores (team_name, chunk_text, embedding) rows in the DB
"""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

from dotenv import load_dotenv

# Load .env before importing anything that reads settings
load_dotenv()

from sqlalchemy import delete  # noqa: E402

from slackops.db.connection import AsyncSessionLocal  # noqa: E402
from slackops.db.models import TeamOwnershipDoc  # noqa: E402
from slackops.rag.ingestion import ingest_all_docs  # noqa: E402

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger(__name__)

DOCS_DIR = Path(__file__).parent.parent / "docs" / "team_ownership"


async def main() -> None:
    if not DOCS_DIR.exists():
        logger.error("Docs directory not found: %s", DOCS_DIR)
        sys.exit(1)

    md_files = list(DOCS_DIR.glob("*.md"))
    if not md_files:
        logger.error("No .md files found in %s", DOCS_DIR)
        sys.exit(1)

    logger.info("Found %d team docs to ingest: %s", len(md_files), [f.name for f in md_files])

    async with AsyncSessionLocal() as session:
        # Clear existing embeddings before re-indexing
        deleted = await session.execute(delete(TeamOwnershipDoc))
        await session.commit()
        logger.info("Cleared %d existing embedding rows", deleted.rowcount)

        results = await ingest_all_docs(session, DOCS_DIR)

    total = sum(results.values())
    logger.info("Ingestion complete | %d teams | %d total chunks stored", len(results), total)
    for team, count in results.items():
        logger.info("  %s: %d chunks", team, count)


if __name__ == "__main__":
    asyncio.run(main())
