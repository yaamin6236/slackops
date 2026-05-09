"""Jira REST API client.

Uses the Jira Cloud REST API v3 with basic auth (email + API token).
API token docs: https://id.atlassian.com/manage-profile/security/api-tokens

We use httpx (async HTTP client) instead of the official Jira Python library
because it gives us full control and is simpler to understand.

AUTH
----
Jira Cloud uses HTTP Basic Auth where the username is your Atlassian email
and the password is an API token (not your account password).
The credentials are base64-encoded as "email:token" in the Authorization header.
"""

from __future__ import annotations

import logging
from base64 import b64encode
from typing import Any

import httpx

from slackops.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


def _get_auth_headers() -> dict[str, str]:
    """Build the Authorization header for Jira Cloud basic auth."""
    credentials = f"{settings.jira_email}:{settings.jira_api_token}"
    encoded = b64encode(credentials.encode("utf-8")).decode("utf-8")
    return {
        "Authorization": f"Basic {encoded}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


async def create_ticket(
    title: str,
    description: str,
    ticket_type: str,
    priority: str,
    team: str,
    labels: list[str] | None = None,
) -> str:
    """Create a Jira issue and return the ticket key (e.g. 'ENG-42').

    Falls back to a LOCAL-XXXX key stored only in the DB when Jira credentials
    are not configured — useful for local development and testing.
    """
    if not settings.jira_enabled:
        return await _create_local_ticket(title, description, ticket_type, priority, team)

    return await _create_jira_ticket(title, description, ticket_type, priority, team, labels)


async def _create_local_ticket(
    title: str,
    description: str,
    ticket_type: str,
    priority: str,
    team: str,
) -> str:
    """Generate a LOCAL-XXXX key by counting existing tickets in the DB.

    The full record is already written to the tickets table by the Slack handler
    after run_agent() returns — this just produces the key that goes into that row.
    """
    from sqlalchemy import func, select
    from slackops.db.connection import AsyncSessionLocal
    from slackops.db.models import Ticket

    async with AsyncSessionLocal() as session:
        result = await session.execute(select(func.count()).select_from(Ticket))
        count = (result.scalar() or 0) + 1

    ticket_key = f"LOCAL-{count}"
    logger.info(
        "Jira not configured — storing locally | key=%s type=%s priority=%s team=%s",
        ticket_key, ticket_type, priority, team,
    )
    return ticket_key


_JIRA_TYPE_MAP: dict[str, str] = {
    "Bug": "Story",      # SCRUM project has no Bug type — track as Story + label
    "Story": "Story",
    "Task": "Task",
    "Incident": "Task",  # SCRUM project has no Incident type — track as Task + label
}


async def _create_jira_ticket(
    title: str,
    description: str,
    ticket_type: str,
    priority: str,
    team: str,
    labels: list[str] | None = None,
) -> str:
    """POST to the Jira REST API v3 create issue endpoint."""
    url = f"{settings.jira_url}/rest/api/3/issue"

    # Jira description uses the Atlassian Document Format (ADF) — a structured
    # JSON format. We wrap plain text in the simplest ADF paragraph structure.
    adf_description = _plain_text_to_adf(description)

    # Map internal type to what the SCRUM project actually supports.
    # We preserve the original type as a label so it's visible in Jira.
    jira_issue_type = _JIRA_TYPE_MAP.get(ticket_type, "Task")
    type_label = ticket_type.lower()  # e.g. "bug", "incident" still visible as label

    payload: dict[str, Any] = {
        "fields": {
            "project": {"key": settings.jira_project_key},
            "summary": title,
            "description": adf_description,
            "issuetype": {"name": jira_issue_type},
            "priority": {"name": priority},
            "labels": (labels or []) + ["slack-bot", type_label, f"team-{team.lower().replace(' ', '-')}"],
        }
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(url, headers=_get_auth_headers(), json=payload)

    if response.status_code == 201:
        ticket_key = response.json()["key"]
        logger.info(
            "Created Jira ticket %s | type=%s priority=%s team=%s",
            ticket_key, ticket_type, priority, team,
        )
        return ticket_key

    # Never expose raw Jira error details to callers — log internally only
    logger.error(
        "Jira ticket creation failed | status=%d body=%s",
        response.status_code,
        response.text[:500],
    )
    raise JiraError(f"Failed to create ticket (HTTP {response.status_code})")


async def get_ticket(ticket_key: str) -> dict[str, Any]:
    """Fetch a Jira issue by key. Used for duplicate verification."""
    url = f"{settings.jira_url}/rest/api/3/issue/{ticket_key}"
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.get(url, headers=_get_auth_headers())

    if response.status_code == 200:
        data = response.json()
        return {
            "key": data["key"],
            "summary": data["fields"]["summary"],
            "status": data["fields"]["status"]["name"],
            "url": f"{settings.jira_url}/browse/{data['key']}",
        }

    raise JiraError(f"Failed to fetch ticket {ticket_key} (HTTP {response.status_code})")


def _plain_text_to_adf(text: str) -> dict[str, Any]:
    """Wrap plain text in the minimal Atlassian Document Format structure.

    ADF is required for the description field in Jira Cloud REST API v3.
    """
    # Split on double newlines to create separate paragraphs
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]

    return {
        "type": "doc",
        "version": 1,
        "content": [
            {
                "type": "paragraph",
                "content": [{"type": "text", "text": para}],
            }
            for para in paragraphs
        ],
    }


class JiraError(Exception):
    """Raised when a Jira API call fails. Never expose raw Jira errors externally."""
