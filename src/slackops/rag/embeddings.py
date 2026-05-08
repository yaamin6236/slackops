"""Voyage AI embedding calls.

Voyage AI is Anthropic's recommended embedding partner. We use the voyage-3
model which produces 1024-dimensional vectors — matching our pgvector column.

WHY EMBEDDINGS
--------------
An embedding is a list of 1024 floating-point numbers that encodes the
*semantic meaning* of a piece of text. Texts with similar meaning end up
close together in this 1024-dimensional space (low cosine distance).

This is how RAG routing works:
  - At ingestion time: embed each chunk of team ownership docs and store the
    vector in PostgreSQL (the "knowledge base").
  - At query time: embed the incoming Slack message and find the stored vectors
    that are closest to it. Those chunks tell us which team owns the component.
"""

from __future__ import annotations

import logging

import voyageai

from slackops.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

# Reuse a single client across the process lifetime
_voyage_client = voyageai.Client(api_key=settings.voyage_api_key)


async def embed_text(text: str) -> list[float]:
    """Embed a single string and return a 1024-dim vector.

    Voyage AI's client is synchronous. We call it directly here; in a
    high-throughput system you'd run it in a thread pool via asyncio.to_thread().
    """
    result = _voyage_client.embed([text], model=settings.voyage_model)
    # result.embeddings is a list of lists — take the first (and only) one
    return result.embeddings[0]


async def embed_batch(texts: list[str]) -> list[list[float]]:
    """Embed multiple strings in a single API call (more efficient than one-by-one).

    Voyage AI supports batches up to 128 inputs per call.
    """
    if not texts:
        return []

    logger.info("Embedding batch of %d texts with %s", len(texts), settings.voyage_model)
    result = _voyage_client.embed(texts, model=settings.voyage_model)
    return result.embeddings
