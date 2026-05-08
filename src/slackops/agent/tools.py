"""Tool definitions for the Slack → Jira agent.

Each tool has two parts:
  1. A SCHEMA — a JSON Schema dict that is sent to Claude in the API request.
     Claude reads this to understand what tools are available and what inputs
     to provide when it wants to call one.

  2. An IMPLEMENTATION — the async Python function that actually runs when
     Claude calls that tool. The agent loop in loop.py dispatches to these.

How tool calling works at the API level:
  - You pass `tools=[SCHEMA_1, SCHEMA_2, ...]` in the messages.create() call.
  - When Claude decides to use a tool it returns stop_reason="tool_use" and
    includes a `tool_use` block in its response with the tool name and inputs.
  - You run the implementation, get the result, and feed it back as a
    `tool_result` message. Then Claude continues.
"""

from __future__ import annotations

import logging
from typing import Any

from slackops.db.connection import AsyncSessionLocal
from slackops.rag.retrieval import search_duplicate_tickets_db, search_team_ownership_db

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Tool schemas — these are sent verbatim to the Claude API
# ---------------------------------------------------------------------------

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "name": "classify_ticket",
        "description": (
            "Analyse the Slack message and extract structured ticket information: "
            "a short title, a clear description suitable for a Jira ticket, and the "
            "ticket type (bug, feature, question, or incident). "
            "Call this tool first before any other tool."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "title": {
                    "type": "string",
                    "description": "A concise ticket title (max 100 chars)",
                },
                "description": {
                    "type": "string",
                    "description": (
                        "A well-formed Jira ticket description that gives an engineer "
                        "enough context to act on it"
                    ),
                },
                "ticket_type": {
                    "type": "string",
                    "enum": ["Bug", "Story", "Task", "Incident"],
                    "description": "The Jira issue type that best fits this message",
                },
                "priority": {
                    "type": "string",
                    "enum": ["Highest", "High", "Medium", "Low", "Lowest"],
                    "description": "Inferred priority based on urgency/impact language",
                },
            },
            "required": ["title", "description", "ticket_type", "priority"],
        },
    },
    {
        "name": "search_team_ownership",
        "description": (
            "Search the team ownership documentation using semantic similarity to "
            "find which engineering team owns the component or area described in "
            "the message. Returns the top matching teams with their ownership context."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": (
                        "A search query describing the technical area, component, or "
                        "service the ticket is about"
                    ),
                },
                "top_k": {
                    "type": "integer",
                    "description": "Number of results to return (default 3)",
                    "default": 3,
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "search_duplicate_tickets",
        "description": (
            "Check whether a similar Jira ticket has already been created by searching "
            "existing tickets using semantic similarity. Returns the most similar "
            "existing tickets if any are found above the similarity threshold."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The ticket title and description to search for duplicates of",
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "create_jira_ticket",
        "description": (
            "Create a Jira ticket with the provided details. Only call this tool after "
            "classify_ticket and search_team_ownership have been called, and only if "
            "no duplicate ticket was found."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "title": {
                    "type": "string",
                    "description": "Ticket title / summary",
                },
                "description": {
                    "type": "string",
                    "description": "Full ticket description in plain text",
                },
                "ticket_type": {
                    "type": "string",
                    "enum": ["Bug", "Story", "Task", "Incident"],
                },
                "priority": {
                    "type": "string",
                    "enum": ["Highest", "High", "Medium", "Low", "Lowest"],
                },
                "team": {
                    "type": "string",
                    "description": "The engineering team to assign this ticket to",
                },
                "labels": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional Jira labels (e.g. ['slack-bot', 'auto-created'])",
                },
            },
            "required": ["title", "description", "ticket_type", "priority", "team"],
        },
    },
    {
        "name": "get_ticket_template",
        "description": (
            "Get the required and optional fields for a specific Jira project and "
            "issue type. Useful for understanding what additional fields to populate."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "ticket_type": {
                    "type": "string",
                    "enum": ["Bug", "Story", "Task", "Incident"],
                },
            },
            "required": ["ticket_type"],
        },
    },
]

# ---------------------------------------------------------------------------
# Tool implementations — one async function per tool
# ---------------------------------------------------------------------------

async def classify_ticket(
    title: str,
    description: str,
    ticket_type: str,
    priority: str,
) -> dict[str, Any]:
    """This tool is handled entirely by Claude's reasoning — no external call needed.

    The agent loop detects this tool and returns the inputs directly as the
    "result", since Claude has already done the classification work by choosing
    the values to pass in.
    """
    return {
        "title": title,
        "description": description,
        "ticket_type": ticket_type,
        "priority": priority,
    }


async def search_team_ownership(query: str, top_k: int = 3) -> dict[str, Any]:
    """Embed the query with Voyage AI and run a pgvector cosine similarity search
    against the team ownership docs table."""
    async with AsyncSessionLocal() as session:
        results = await search_team_ownership_db(session, query, top_k=top_k)
    return {"matches": results}


async def search_duplicate_tickets(query: str) -> dict[str, Any]:
    """Check for semantically similar existing tickets."""
    async with AsyncSessionLocal() as session:
        results = await search_duplicate_tickets_db(session, query)
    return {"duplicates": results}


async def create_jira_ticket(
    title: str,
    description: str,
    ticket_type: str,
    priority: str,
    team: str,
    labels: list[str] | None = None,
) -> dict[str, Any]:
    """Delegate to the Jira integration client. Imported here to avoid a
    circular dependency between tools → jira → tools."""
    from slackops.integrations.jira import create_ticket

    ticket_key = await create_ticket(
        title=title,
        description=description,
        ticket_type=ticket_type,
        priority=priority,
        team=team,
        labels=labels or ["slack-bot"],
    )
    return {"jira_ticket_key": ticket_key, "status": "created"}


async def get_ticket_template(ticket_type: str) -> dict[str, Any]:
    """Return a static template describing required/optional fields for each
    issue type. In a real project this would call the Jira meta API."""
    templates: dict[str, dict[str, Any]] = {
        "Bug": {
            "required": ["title", "description", "priority"],
            "optional": ["steps_to_reproduce", "expected_behaviour", "actual_behaviour"],
            "note": "Include browser/OS info if UI-related",
        },
        "Story": {
            "required": ["title", "description"],
            "optional": ["acceptance_criteria", "story_points"],
            "note": "Frame as 'As a <user> I want <goal> so that <reason>'",
        },
        "Task": {
            "required": ["title", "description"],
            "optional": ["due_date", "story_points"],
            "note": "Should be completable in one sprint",
        },
        "Incident": {
            "required": ["title", "description", "priority"],
            "optional": ["severity", "affected_services", "on_call_responder"],
            "note": "Set priority=Highest for P0/P1 incidents",
        },
    }
    return templates.get(ticket_type, {})


# ---------------------------------------------------------------------------
# Dispatcher — called by the agent loop
# ---------------------------------------------------------------------------

TOOL_IMPLEMENTATIONS = {
    "classify_ticket": classify_ticket,
    "search_team_ownership": search_team_ownership,
    "search_duplicate_tickets": search_duplicate_tickets,
    "create_jira_ticket": create_jira_ticket,
    "get_ticket_template": get_ticket_template,
}


async def execute_tool(tool_name: str, tool_input: dict[str, Any]) -> str:
    """Look up the tool implementation by name and call it.

    Returns a JSON-serialisable string that gets fed back to Claude as a
    tool_result message.
    """
    import json

    impl = TOOL_IMPLEMENTATIONS.get(tool_name)
    if impl is None:
        logger.warning("Unknown tool requested: %s", tool_name)
        return json.dumps({"error": f"Unknown tool: {tool_name}"})

    logger.info("Executing tool: %s | inputs: %s", tool_name, list(tool_input.keys()))
    result = await impl(**tool_input)
    return json.dumps(result)
