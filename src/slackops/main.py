"""FastAPI application entry point.

Wires together:
  - Slack Bolt (mounted at /slack/events)
  - Startup logging configuration
  - Health check endpoint
"""

from __future__ import annotations

import logging
import logging.config
import os
import ssl

from contextlib import asynccontextmanager
from typing import AsyncGenerator

# macOS python.org installs ship with an empty openssl bundle — point at certifi
# so Slack Bolt and httpx can verify TLS certificates without disabling verification.
try:
    import certifi
    os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    os.environ.setdefault("REQUESTS_CA_BUNDLE", certifi.where())
except ImportError:
    pass

from fastapi import FastAPI, Request, Response

from slackops.config import get_settings

settings = get_settings()


def configure_logging() -> None:
    logging.config.dictConfig({
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "default": {
                "format": "%(asctime)s | %(levelname)s | %(name)s | %(message)s",
                "datefmt": "%Y-%m-%dT%H:%M:%S",
            }
        },
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "formatter": "default",
            }
        },
        "root": {
            "level": settings.log_level.upper(),
            "handlers": ["console"],
        },
    })


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    configure_logging()
    logger = logging.getLogger(__name__)
    logger.info("SlackOps starting up | model=%s", settings.anthropic_model)
    yield
    logger.info("SlackOps shutting down")


app = FastAPI(
    title="SlackOps",
    description="Slack → Jira agentic ticket bot",
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


# Mount Slack Bolt handler — all Slack events arrive at /slack/events
from slackops.integrations.slack import handler as slack_handler  # noqa: E402


@app.post("/slack/events")
async def slack_events(request: Request) -> Response:
    return await slack_handler.handle(request)
