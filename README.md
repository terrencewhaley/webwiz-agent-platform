# Web Wiz Agent Platform

A multi-tenant AI receptionist for small businesses. A client's website visitors chat with a bot that answers from **that client's own documents**, captures leads, and emails the business owner. One backend serves many clients, with each client's data kept strictly separate.

Built by [The Web Wiz](https://thewebwiz.us) to run on AWS for under $30/month across 10+ clients.

> **Status:** in active development, built one milestone at a time. See [Roadmap](#roadmap).

## How it works

```mermaid
flowchart LR
    V[Website visitor] --> W[Chat widget]
    W --> C["/v1/chat"]
    C -->|question| E[Embeddings API]
    C -->|"top-5 similar chunks<br/>(this tenant only)"| DB[(Postgres + pgvector)]
    C -->|"question + chunks"| L[Claude]
    C -->|new lead| N[Email alert]
    A[Admin] --> AD["/v1/admin"]
    AD -->|"extract, chunk"| E
    AD -->|"chunks + vectors"| DB
    AD -->|original file| S[(File storage: local / S3)]
```

This is **retrieval-augmented generation (RAG)**: the model never searches anything itself. The server finds the most relevant slices of the client's documents with a vector similarity query, then passes only those to the model alongside the visitor's question.

## Design decisions

- **Strict multi-tenant isolation.** Every query on tenant data filters by `tenant_id`, including the vector search. Tests prove one tenant can't read, replace, or delete another's data.
- **Source-scoped re-sync.** Updating one document deletes and re-inserts only that document's chunks, atomically, so the bot never sees a half-updated source.
- **Swappable backends (strategy pattern).** Storage (`local` or S3), embeddings (`openai` or a free `fake` for offline tests) and alerts (`console` or SES) are chosen by environment variable. The same code runs on a laptop and on AWS, and the test suite needs no cloud account or API key.
- **Cost-first infrastructure.** One small Postgres with `pgvector` instead of a managed vector database, Fargate tasks in public subnets instead of a NAT gateway, and direct SDKs instead of an orchestration framework.
- **Safe URL ingestion.** The web-page importer rejects internal and cloud-metadata addresses (SSRF), re-checks every redirect, and caps size and time.
- **Developer console with an "Agent X-Ray".** With `DEBUG=true`, `/dev` serves a single-file page for chatting with any client's bot while watching what happened: retrieved chunks with similarity scores, the exact prompt Claude received, tool calls, token usage and cost. The trace is only returned to requests with a valid admin key, the page is a 404 in production, and the app refuses to start with debug on outside local/test.
- **A bounded agent loop.** Claude can search the client's documents, save a lead or fetch the booking link, but never more than a configured number of round trips per visitor message. The tenant is injected by the server and every tool rejects extra arguments, so neither a visitor nor a poisoned document can point a tool at another client's data. Tool failures become messages Claude can recover from, not crashes. Behavior was checked against the live model, not just mocks.
- **Per-client browser access.** Each client lists the websites allowed to embed its widget. Browser access (CORS) is granted only to origins some active client registered, and each endpoint then re-checks the origin against that client's own list. Admin routes get no CORS headers at all. The widget's brand color is validated as `#rrggbb` because it is placed in CSS.
- **Usage metering and plan limits.** Every AI reply is logged with its token counts, and each client has a monthly reply limit, so pricing is based on measured cost.

## Tech stack

Python 3.12 · FastAPI · async SQLAlchemy 2 · Alembic · PostgreSQL 16 + pgvector · Anthropic API (replies) · OpenAI API (embeddings) · boto3 (S3, SES) · Docker · pytest. Planned: React + Tailwind widget in a Shadow DOM, Terraform, ECS Fargate, GitHub Actions.

## Roadmap

| # | Milestone | Status |
|---|---|---|
| 1 | Local infra, database schema, migrations, health check | Done |
| 2 | Document ingestion (PDF, URL, rules), chunking, embeddings, per-source re-sync | Done |
| 3 | Chat endpoint with vector search, Claude replies, lead capture, alerts, usage limits, dev console | Done |
| 4 | Embeddable chat widget and admin dashboard | In progress (server side built: widget config, per-client CORS, lead and usage reports) |
| 5 | Production Docker image, Terraform, ECS Fargate deployment | Planned |
| 6 | Stripe subscriptions and online purchase on thewebwiz.us | Planned |
| 7 | DevSecOps security review of the whole platform. **Must be complete before go-live.** | Planned (running list: [docs/security-backlog.md](docs/security-backlog.md)) |

## Run it locally

Requires Docker and [uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env                  # then edit as needed
docker compose up -d --wait db        # Postgres 16 + pgvector
cd backend
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload  # API docs: http://localhost:8000/docs
                                      # dev console (DEBUG=true): http://localhost:8000/dev
uv run pytest                         # tests use an isolated webwiz_test database
```

`EMBEDDING_BACKEND=fake` (the default in `.env.example`) lets everything run without API keys.

## Repository layout

```
backend/app/api/          HTTP routes (health, admin, chat, dev console)
backend/app/static/       dev console page (served only when DEBUG=true)
backend/app/ingestion/    extract text, chunk, safe URL fetch, per-source replace
backend/app/retrieval.py  tenant-scoped vector search
backend/app/llm.py        Claude replies
backend/app/storage.py    local / S3 file storage
backend/app/embeddings.py OpenAI / fake embeddings
backend/alembic/          database migrations
backend/tests/            unit and integration tests
docs/                     learning notes
```

## How this was built

Developed with [Claude Code](https://claude.com/claude-code) as an AI pair-programmer, one milestone at a time. The author directs the architecture and verifies each milestone, and writes selected parts by hand (for example, the Claude API call in `llm.py`).
