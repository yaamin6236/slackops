"""Slack Bolt event handlers.

HOW SLACK BOLT WORKS
---------------------
Slack Bolt is Slack's official Python framework. You register handlers for
specific event types using decorators, and Bolt handles:
  - Signature verification (HMAC-SHA256 of the raw request body)
  - URL verification challenge (Slack sends a challenge on first setup)
  - Ack() — you must call ack() within 3 seconds or Slack retries the event
  - The event payload parsing

IMPORTANT: Slack requires a 200 response within 3 seconds. For longer work
(like calling Claude) we ack() immediately, then process in a background task.

EVENT FLOW
----------
User types "@slackbot <message>" or uses the /ticket slash command
  → Slack POSTs to our /slack/events endpoint
  → Bolt verifies the signature using SLACK_SIGNING_SECRET
  → Our handler acks() immediately
  → We dispatch to the agent loop asynchronously
  → We post the result back to the channel via client.chat_postMessage()
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from slack_bolt.async_app import AsyncApp
from slack_bolt.adapter.fastapi.async_handler import AsyncSlackRequestHandler

from slackops.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

# The AsyncApp handles all signature verification automatically using
# SLACK_SIGNING_SECRET — you never need to verify signatures manually.
slack_app = AsyncApp(
    token=settings.slack_bot_token,
    signing_secret=settings.slack_signing_secret,
)

handler = AsyncSlackRequestHandler(slack_app)


@slack_app.event("app_mention")
async def handle_mention(event: dict[str, Any], say: Any, client: Any) -> None:
    """Handle @bot mentions in channels.

    The user mentions the bot in a channel with their ticket request.
    We ack immediately (implicit in Bolt) then run the agent in the background.
    """
    message_text = event.get("text", "")
    user_id = event.get("user", "unknown")
    channel_id = event.get("channel", "unknown")
    message_ts = event.get("ts", "unknown")

    # Strip the bot mention from the message text (<@BOTID> prefix)
    clean_text = _strip_mention(message_text)

    if not clean_text.strip():
        await say("Please include a description of the issue after mentioning me.")
        return

    # Post a thinking message immediately so the user knows we're working
    thinking_response = await client.chat_postMessage(
        channel=channel_id,
        text=":hourglass_flowing_sand: Processing your ticket request...",
        thread_ts=message_ts,
    )

    # Run the agent in a background task — don't block the event handler
    asyncio.create_task(
        _process_and_reply(
            message_text=clean_text,
            user_id=user_id,
            channel_id=channel_id,
            thread_ts=message_ts,
            client=client,
            thinking_ts=thinking_response["ts"],
        )
    )


@slack_app.command("/ticket")
async def handle_slash_command(ack: Any, command: dict[str, Any], client: Any) -> None:
    """Handle the /ticket slash command.

    Users can type: /ticket The checkout button is broken on mobile
    """
    await ack()  # Must ack within 3 seconds

    message_text = command.get("text", "").strip()
    user_id = command.get("user_id", "unknown")
    channel_id = command.get("channel_id", "unknown")

    if not message_text:
        await client.chat_postMessage(
            channel=channel_id,
            text="Usage: `/ticket <description of the issue>`",
        )
        return

    thinking_response = await client.chat_postMessage(
        channel=channel_id,
        text=":hourglass_flowing_sand: Creating your Jira ticket...",
    )

    asyncio.create_task(
        _process_and_reply(
            message_text=message_text,
            user_id=user_id,
            channel_id=channel_id,
            thread_ts=thinking_response["ts"],
            client=client,
            thinking_ts=thinking_response["ts"],
        )
    )


async def _process_and_reply(
    message_text: str,
    user_id: str,
    channel_id: str,
    thread_ts: str,
    client: Any,
    thinking_ts: str,
) -> None:
    """Run the agent and post the result back to Slack.

    This runs in a background asyncio task so Bolt's 3-second window isn't a problem.
    """
    from slackops.agent.loop import run_agent
    from slackops.db.connection import AsyncSessionLocal
    from slackops.db.models import Ticket, TicketEmbedding
    from slackops.rag.embeddings import embed_text
    import uuid

    try:
        # Check rate limit before running the expensive agent
        rate_limited = await _check_rate_limit(user_id)
        if rate_limited:
            await client.chat_update(
                channel=channel_id,
                ts=thinking_ts,
                text=f":warning: <@{user_id}> You've hit the rate limit ({settings.rate_limit_per_user_per_hour} tickets/hour). Please try again later.",
            )
            return

        result = await run_agent(
            slack_message=message_text,
            slack_user=user_id,
            slack_channel=channel_id,
        )

        # Persist audit record + embedding
        async with AsyncSessionLocal() as session:
            ticket = Ticket(
                id=uuid.uuid4(),
                slack_message_id=thread_ts,
                slack_channel=channel_id,
                slack_user=user_id,
                original_message=message_text,
                jira_ticket_key=result.jira_ticket_key,
                assigned_team=result.assigned_team,
                ticket_type=result.ticket_type,
                agent_trace={"messages": [str(m) for m in result.trace]},
            )
            session.add(ticket)
            await session.flush()  # get ticket.id before commit

            # Store embedding for future duplicate detection
            embedding = await embed_text(message_text)
            ticket_emb = TicketEmbedding(
                id=uuid.uuid4(),
                ticket_id=ticket.id,
                embedding=embedding,
            )
            session.add(ticket_emb)
            await session.commit()

        # Format the reply
        reply_text = _format_result_message(result, user_id)
        await client.chat_update(
            channel=channel_id,
            ts=thinking_ts,
            text=reply_text,
        )

    except Exception:
        logger.exception("Agent processing failed | user=%s channel=%s", user_id, channel_id)
        await client.chat_update(
            channel=channel_id,
            ts=thinking_ts,
            text=":x: Something went wrong while creating your ticket. Please try again or create it manually.",
        )


async def _check_rate_limit(user_id: str) -> bool:
    """Return True if the user has exceeded their hourly ticket creation limit."""
    from datetime import datetime, timezone, timedelta
    from sqlalchemy import select, func
    from slackops.db.connection import AsyncSessionLocal
    from slackops.db.models import RateLimit

    window_start = datetime.now(timezone.utc) - timedelta(hours=1)

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(func.sum(RateLimit.count))
            .where(RateLimit.slack_user == user_id)
            .where(RateLimit.window_start >= window_start)
        )
        total = result.scalar() or 0

        if total >= settings.rate_limit_per_user_per_hour:
            return True

        # Increment counter
        rate_entry = RateLimit(slack_user=user_id, count=1)
        session.add(rate_entry)
        await session.commit()

    return False


def _strip_mention(text: str) -> str:
    """Remove the <@BOTID> mention prefix from an app_mention event text."""
    import re
    return re.sub(r"^<@[A-Z0-9]+>\s*", "", text).strip()


def _format_result_message(result: Any, user_id: str) -> str:
    """Format the agent result as a Slack message."""
    if result.duplicate_of:
        return (
            f":information_source: <@{user_id}> A similar ticket already exists: "
            f"*{result.duplicate_of}*. No new ticket was created."
        )
    if result.jira_ticket_key:
        return (
            f":white_check_mark: <@{user_id}> Ticket created: *{result.jira_ticket_key}* "
            f"| Team: *{result.assigned_team}* | Type: *{result.ticket_type}*"
        )
    return f":x: <@{user_id}> Could not create ticket: {result.message}"
