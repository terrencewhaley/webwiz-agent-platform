# Web Wiz Agent Platform

A multi-tenant AI receptionist for small businesses. A client's website visitors chat with a bot that answers from **that client's own documents**, captures leads, and emails the business owner. One backend serves many clients, with each client's data kept strictly separate.

Built by [The Web Wiz](https://thewebwiz.us) to run on AWS for about $55/month (verified list prices, including the load balancer) across 10+ clients, so a single paying client covers the infrastructure.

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
- **A widget built for hostile environments.** It lives in a Shadow DOM; its host element resets every inherited property with `!important` (important rules inside a shadow root beat the host page's); Tailwind's `rem` units are converted to pixels so sites that change the root font size can't resize it; it attaches to `<html>` so a `transform` on `<body>` can't move it; it keeps keystrokes from site-wide shortcuts. It never sends cookies, validates every server response, times out every request and stays invisible if misconfigured. Each protection has a test that was verified to fail when the protection is removed.
- **A locked-down admin console.** The dashboard is served by the API under a strict Content-Security-Policy (no inline script, no outside hosts, no framing; verified against the real server with a violation listener), keeps the admin key in `sessionStorage` only, exports CSV with spreadsheet-formula defusing, and wrong admin keys trigger a per-IP lockout that also refuses the correct key while active.
- **Usage metering and plan limits.** Every AI reply is logged with its token counts, and each client has a monthly reply limit, so pricing is based on measured cost.

## Tech stack

Python 3.12 · FastAPI · async SQLAlchemy 2 · Alembic · PostgreSQL 16 + pgvector · Anthropic API (replies) · OpenAI API (embeddings) · boto3 (S3, SES) · Docker · pytest. React + TypeScript + Tailwind widget in a Shadow DOM (Vite). Planned: Terraform, ECS Fargate, GitHub Actions.

## Roadmap

| # | Milestone | Status |
|---|---|---|
| 1 | Local infra, database schema, migrations, health check | Done |
| 2 | Document ingestion (PDF, URL, rules), chunking, embeddings, per-source re-sync | Done |
| 3 | Chat endpoint with vector search, Claude replies, lead capture, alerts, usage limits, dev console | Done |
| 4 | Embeddable widget and admin dashboard, core polish | **Built.** Shadow DOM widget (bar UI, tap-to-answer cards, optional microphone, per-client starter questions), admin dashboard, hostile-CSS browser tests, backoff retries on LLM calls, `intent`/`urgency` triage on leads. Still to do by hand: try the microphone on real devices (checklist in [docs/widget-ui-guide.md](docs/widget-ui-guide.md)) |
| 5 | AWS production deployment: Docker image, Terraform, ECS Fargate, RDS Postgres + pgvector, S3, SES, GitHub Actions CI/CD behind an Application Load Balancer (about $55/month), then **Gate A** security pass | Planned |
| 6 | Stripe billing and tenant self-service: subscriptions and checkout on thewebwiz.us; owner portal (leads, usage, own rules/documents); outbound webhooks for Zapier/Make/CRMs; instant SMS owner alerts | Planned |
| 7 | Channel-agnostic calendar booking and maintenance: Google Calendar OAuth with `check_availability` / `book_appointment` (explicit confirmation before any write), usable from the web widget and a future 2-way SMS channel; weekly URL re-sync that only re-embeds changed pages | Planned |
| 8 | Security review and automated regression evals: DevSecOps review ([docs/security-backlog.md](docs/security-backlog.md)) and a "Golden Question" eval CLI (`uv run python -m app.eval`). **Gate B: complete before onboarding clients beyond the pilot.** | Planned |

Two security gates: **Gate A** (a focused pass at the end of Milestone 5) allows one pilot client with real data; **Gate B** (Milestone 8) is required before wider rollout. Features in 6 and 7 ship with their own security checks. Full detail per milestone is in [PRD.md](PRD.md).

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

## Embedding the widget

A client pastes one line into their website:

```html
<script src="https://YOUR-API/widget.js" data-tenant="their-slug" defer></script>
```

The widget draws itself inside a Shadow DOM so the host site's CSS can't break it and its CSS can't leak out.
That claim is tested in real Chrome against a deliberately hostile stylesheet (see `frontend/e2e`). Build it with
`cd frontend && npm run build`; the API then serves it at `/widget.js`. See [docs/widget-ui-guide.md](docs/widget-ui-guide.md).

## Admin dashboard

A React single-page app, served by the API itself at `/admin`: manage clients (settings, brand color with live preview,
allowed websites, plan size, on/off switch), teach each assistant (rules, web pages, files, re-sync, edit), review leads
(CSV export), see monthly usage and estimated cost, and copy the website embed code. It reuses the thewebwiz.us design
tokens, and the login screen has a lazily loaded three.js scene (skipped for reduced-motion, and replaced by a plain
gradient where WebGL isn't available).

```bash
cd frontend && npm run build:admin     # builds into backend/app/static/admin; the API serves it at /admin
npm run dev:admin                      # live development at http://localhost:5174/admin/ (talks to the API on :8000)
```

## Deployment picture (Milestone 5 plan)

```mermaid
flowchart LR
    subgraph Visitor["Visitor's browser"]
        Site["Client's website<br/>(hosted anywhere)"] -->|script tag| W["widget.js"]
    end
    subgraph AWS["AWS, us-east-2"]
        ALB["Load balancer<br/>(HTTPS)"] --> C
        subgraph C["One Docker container on ECS Fargate"]
            API["FastAPI server"]
            WJ["widget.js"]
            ADM["/admin dashboard"]
        end
        C --> DB[("RDS Postgres + pgvector")]
        C --> S3[("S3 files")]
        C --> SES["SES email"]
        C --> SM["Secrets Manager"]
    end
    W -->|loads widget.js, then chats over HTTPS| ALB
    Admin["Admin's browser"] --> ALB
    C --> OAI["OpenAI: text to numbers"]
    C --> CL["Claude: replies"]
```

No Kubernetes: one container on ECS Fargate does the job at a small fraction of the cost. Docker is only the packaging:
the image holds the API plus the built widget and dashboard, so the same image runs on a laptop or on AWS. What changes
between the two is configuration (environment variables choose local folder vs S3, console vs SES, and so on).

## Repository layout

```
backend/app/api/          HTTP routes (health, admin, chat, dev console)
backend/app/static/       dev console page (served only when DEBUG=true); widget build output
frontend/                 the embeddable widget: Vite + React + TypeScript + Tailwind 3 (Node 24)
frontend/e2e/             real-Chrome tests, including a deliberately hostile host page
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
