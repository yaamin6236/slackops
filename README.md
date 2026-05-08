# SlackOps — Slack → Jira Agentic Ticket Bot

An agentic AI system that listens for Slack messages, autonomously reasons about them using Claude's tool calling API, routes them to the correct engineering team via a RAG pipeline, detects duplicates, and creates structured Jira tickets — all without hardcoded routing rules.

**Stack:** Python · FastAPI · Claude API (tool calling) · Voyage AI (embeddings) · pgvector · PostgreSQL · Slack Bolt · Jira REST API · Railway

---

## How it works

### The agent loop

When a message arrives, the agent runs a `while True` loop that ends only when Claude either creates a ticket or determines it can't:

```
Slack message
    │
    ▼
sanitize_input()          ← strip control chars, truncate, XML-wrap for injection defence
    │
    ▼
┌─────────────────────────────────────────────────────┐
│  AGENT LOOP (src/slackops/agent/loop.py)            │
│                                                     │
│  Claude sees: system prompt + tools + messages      │
│                                                     │
│  stop_reason = "tool_use"  ──► execute tools ──┐    │
│                                    │           │    │
│                              append results    │    │
│                                    └───────────┘    │
│  stop_reason = "end_turn"  ──► exit loop            │
└─────────────────────────────────────────────────────┘
    │
    ▼
validate_output()         ← allow-list check on ticket fields
    │
    ▼
write audit record + embedding to PostgreSQL
    │
    ▼
POST to Jira (or store as LOCAL-N if Jira not configured)
```

Claude autonomously decides the order of tool calls — the code never hardcodes the sequence.

### Tools

| Tool | What it does | Implementation |
|------|-------------|----------------|
| `classify_ticket` | Extract title, description, type (Bug/Story/Task/Incident), priority | Claude reasoning — no external call |
| `search_team_ownership` | Find which team owns the affected component | Voyage AI embed → pgvector cosine search |
| `search_duplicate_tickets` | Check if a similar ticket already exists | Voyage AI embed → pgvector search on existing tickets |
| `create_jira_ticket` | Create the Jira issue | Jira REST API v3 |
| `get_ticket_template` | Get required fields for an issue type | Static config lookup |

### RAG pipeline

Team ownership docs (markdown files per team) are chunked by section, embedded with Voyage AI `voyage-3` (1024-dim vectors), and stored in PostgreSQL via pgvector.

At query time: embed the Slack message → `ORDER BY embedding <=> query_vector` (cosine distance) → return top-k matching team ownership chunks → Claude reads them and picks the right team.

The same pipeline runs on existing tickets for duplicate detection (similarity threshold: 0.92).

### Safety

- **Prompt injection defence** — user content is wrapped in `<slack_message>` XML tags; the system prompt explicitly marks it as untrusted data, not instructions
- **Output validation** — all tool inputs are validated against an allow-list before execution: `ticket_type` and `priority` must be known values, labels can't contain spaces, titles are length-capped
- **Iteration ceiling** — the agent loop hard-stops at 10 iterations regardless of Claude's behaviour
- **Rate limiting** — max 5 ticket creations per Slack user per hour, tracked in PostgreSQL

---

## Project structure

```
slackops/
├── src/slackops/
│   ├── main.py               # FastAPI app + Slack Bolt mount
│   ├── config.py             # Pydantic BaseSettings — fails fast on missing env vars
│   ├── agent/
│   │   ├── loop.py           # ★ The agent loop — start here to understand the project
│   │   ├── tools.py          # Tool schemas (sent to Claude) + implementations (Python)
│   │   └── guardrails.py     # Input sanitization + output allow-list validation
│   ├── rag/
│   │   ├── embeddings.py     # Voyage AI API calls
│   │   ├── ingestion.py      # Chunk → embed → store team ownership docs
│   │   └── retrieval.py      # pgvector cosine similarity search
│   ├── integrations/
│   │   ├── jira.py           # Jira REST API v3 client
│   │   └── slack.py          # Slack Bolt event handlers + background task dispatch
│   ├── db/
│   │   ├── connection.py     # SQLAlchemy async engine + session factory
│   │   ├── models.py         # ORM models: tickets, team_ownership_docs, ticket_embeddings
│   │   └── migrations/       # Alembic migrations
│   └── evals/                # Golden test sets + accuracy runner (Day 2)
├── docs/team_ownership/      # Markdown docs ingested into pgvector
│   ├── backend_team.md
│   ├── frontend_team.md
│   ├── data_team.md
│   └── infra_team.md
├── scripts/
│   └── ingest_docs.py        # One-shot: chunk → embed → store team docs
├── tests/
│   └── test_guardrails.py    # Unit tests for input sanitization + validation
├── docker-compose.yml        # Local postgres + pgvector
└── pyproject.toml
```

---

## Local setup

### Prerequisites

- Python 3.12+
- [uv](https://docs.astral.sh/uv/)
- Docker (for local PostgreSQL)
- [ngrok](https://ngrok.com) (to expose the local server to Slack)

### 1. Clone and install

```bash
git clone <repo>
cd slackops
uv sync
```

### 2. Configure environment

```bash
cp .env.example .env
```

Fill in `.env`:

| Variable | Where to get it |
|----------|----------------|
| `ANTHROPIC_API_KEY` | [console.anthropic.com](https://console.anthropic.com) → API Keys |
| `VOYAGE_API_KEY` | [dash.voyageai.com](https://dash.voyageai.com) → API Keys |
| `SLACK_BOT_TOKEN` | api.slack.com/apps → OAuth & Permissions → Bot Token (`xoxb-...`) |
| `SLACK_SIGNING_SECRET` | api.slack.com/apps → Basic Information → App Credentials |
| `JIRA_URL` | `https://yoursite.atlassian.net` |
| `JIRA_EMAIL` | Your Atlassian account email |
| `JIRA_API_TOKEN` | [id.atlassian.com](https://id.atlassian.com/manage-profile/security/api-tokens) → Create API token |
| `JIRA_PROJECT_KEY` | The short key of your Jira project (e.g. `ENG`) |

> **Jira is optional.** Leave `JIRA_URL` blank and tickets are stored locally in PostgreSQL as `LOCAL-N`. Everything else still works.

### 3. Start the database

```bash
docker compose up -d
uv run alembic upgrade head
```

### 4. Ingest team ownership docs

```bash
uv run python scripts/ingest_docs.py
```

This chunks and embeds the four team ownership docs in `docs/team_ownership/` into pgvector. Re-run whenever the docs change.

> **Note:** Voyage AI's free tier is limited to 3 requests/min. The script paces itself automatically with a 22-second pause between teams (~90s total).

### 5. Start the server

```bash
uv run uvicorn slackops.main:app --reload --app-dir src --port 8000
```

### 6. Expose to Slack via ngrok

```bash
ngrok http 8000
```

Copy the `https://....ngrok-free.app` URL.

### 7. Configure your Slack app

In [api.slack.com/apps](https://api.slack.com/apps) → your app:

**OAuth & Permissions → Bot Token Scopes — add:**
- `app_mentions:read`
- `chat:write`
- `channels:history`
- `channels:read`
- `commands`

**Event Subscriptions → enable, set Request URL to:**
```
https://<your-ngrok-url>/slack/events
```
Subscribe to bot event: `app_mention`

**Slash Commands → Create New Command:**
- Command: `/ticket`
- Request URL: `https://<your-ngrok-url>/slack/events`

**Reinstall the app** after adding scopes.

### 8. Test it

Invite the bot to a channel and try:

```
@slackops The checkout button is broken on mobile Safari
```

or

```
/ticket The database is timing out under load
```

---

## Database schema

```
tickets              — audit trail for every processed message
  id, slack_message_id, slack_user, slack_channel
  original_message, jira_ticket_key, assigned_team, ticket_type
  agent_trace (JSONB) — full Claude conversation stored for debugging/evals
  created_at

team_ownership_docs  — RAG knowledge base
  team_name, chunk_text, embedding (vector 1024), source_file

ticket_embeddings    — duplicate detection index
  ticket_id → tickets, embedding (vector 1024)

rate_limits          — per-user hourly ticket cap
  slack_user, window_start, count
```

Both vector tables use `ivfflat` indexes for fast approximate nearest-neighbour search.

---

## Running tests

```bash
uv run pytest
```

The guardrails test suite (`tests/test_guardrails.py`) covers input sanitization and tool input validation and requires no external services.

---

## Deployment (Railway)

1. Push to GitHub
2. Create a new Railway project → **Deploy from GitHub repo**
3. Add a **PostgreSQL** plugin — Railway provisions it automatically
4. Run `CREATE EXTENSION vector;` in the Railway Postgres console
5. Set all environment variables from `.env` in the Railway dashboard
6. After first deploy, run migrations:
   ```bash
   railway run alembic upgrade head
   ```
7. Run the ingest script once:
   ```bash
   railway run python scripts/ingest_docs.py
   ```
8. Update your Slack app's Request URL to the Railway public URL

---

## Key files to read if you want to understand the code

1. **`agent/loop.py`** — the `while True` loop, `stop_reason` handling, how the message list accumulates across iterations
2. **`agent/tools.py`** — how JSON Schema tool definitions map to Python functions; the dispatcher pattern
3. **`rag/retrieval.py`** — the `<=>` pgvector cosine operator and why cosine similarity works better than euclidean distance for text
4. **`agent/guardrails.py`** — XML-tag injection defence and why allow-listing tool outputs matters
5. **`db/migrations/versions/`** — how pgvector indexes are created (`ivfflat`)
