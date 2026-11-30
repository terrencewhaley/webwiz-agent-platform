# CLAUDE.md — Engineering Rules & Context for Claude Code

## Project Context
This repository (`webwiz-agent-platform`) is a multi-tenant AI receptionist and lead-capture platform built for **The Web Wiz** (`thewebwiz.us`).
- **Owner Profile:** Full-stack software engineer (React, TypeScript, Node.js, PostgreSQL) transitioning into Python backend, AWS cloud infrastructure, and MLOps/AI systems.
- **Primary Goal:** Keep the codebase clean, modular, type-safe, and production-ready for **AWS ECS Fargate** while remaining effortless to run locally via `docker-compose`.

## Repository Structure
```text
webwiz-agent-platform/
├── PRD.md                      # Full product & schema specification
├── CLAUDE.md                   # This file
├── docker-compose.yml          # Local Postgres (pgvector) + Backend + Admin dev setup
├── .env.example                # Required environment variables
├── backend/                    # Python 3.12 + FastAPI
│   ├── app/
│   │   ├── main.py             # FastAPI app entrypoint, CORS, routers
│   │   ├── config.py           # Pydantic BaseSettings (env vars)
│   │   ├── database.py         # Async SQLAlchemy engine & session dependency
│   │   ├── models.py           # Tenant, Source, KnowledgeChunk, Lead ORM models
│   │   ├── schemas.py          # Pydantic request/response schemas
│   │   ├── auth.py             # Admin JWT auth dependency
│   │   ├── services/
│   │   │   ├── rag.py          # Text extraction (PDF/URL), chunking, embeddings, vector search
│   │   │   ├── agent.py        # LLM chat completion + tool-calling loop
│   │   │   ├── aws_s3.py       # boto3 S3 upload/delete (with local fallback)
│   │   │   └── aws_notify.py   # boto3 SES email & SNS SMS alerts (with local log fallback)
│   │   └── routers/
│   │       ├── public.py       # /api/v1/widget/config & /api/v1/chat
│   │       └── admin.py        # /api/v1/admin/* endpoints
│   ├── alembic/                # Database migrations
│   ├── tests/                  # Pytest async integration tests
│   ├── Dockerfile              # Multi-stage slim Python 3.12 image for AWS ECS Fargate
│   └── requirements.txt
├── widget/                     # Embeddable React + Tailwind Chat Bubble
│   ├── src/
│   │   ├── main.tsx            # Mounts widget into Shadow DOM using data-tenant-id
│   │   └── ChatWidget.tsx      # Floating button + chat window + lead state
│   ├── vite.config.ts          # Builds single self-contained IIFE bundle (dist/widget.js)
│   └── package.json
└── admin/                      # Internal React + Tailwind Management Portal
    ├── src/
    │   ├── pages/
    │   │   ├── Login.tsx
    │   │   ├── Tenants.tsx
    │   │   ├── KnowledgeSources.tsx  # PDF upload, URL crawl, custom rules per tenant
    │   │   └── Leads.tsx
    └── package.json
```

## Strict Coding & Architecture Standards
1. **Multi-Tenant Security (Non-Negotiable):** Every database query reading or writing `sources`, `knowledge_chunks`, or `leads` MUST explicitly filter by `tenant_id`. Never allow cross-tenant vector retrieval.
2. **Shadow DOM Isolation in `/widget`:** The embeddable `widget.js` will run on arbitrary client websites (React, WordPress, Wix, static HTML). Mount the React root inside a **Shadow DOM** container so client site CSS never breaks widget Tailwind styles and vice versa.
3. **Local vs. AWS Parity (`boto3`):**
   - Use standard `boto3` clients (`boto3.client("s3")`, `boto3.client("ses")`, `boto3.client("sns")`) relying on IAM Task Roles in AWS ECS (never hardcode AWS keys in code).
   - When `APP_ENV=local`, gracefully fall back to saving uploaded PDFs to `./local_s3/` and logging SES/SNS alerts to stdout so the entire app works offline/locally without AWS credentials.
4. **Clean Source Replacement:** When re-syncing or deleting a `Source`, always delete existing `knowledge_chunks` by `source_id` inside a single database transaction before inserting new chunks.
5. **Python Best Practices:** Use Python 3.12 type hints everywhere, async SQLAlchemy (`AsyncSession`), Pydantic v2 `BaseSettings` for config, and structured JSON logging for AWS CloudWatch compatibility.
6. **Build Incrementally:** Implement and verify one milestone at a time (1. DB + Models -> 2. RAG + S3 -> 3. Agent + Tools -> 4. Widget + Admin UI -> 5. Docker + ECS). Provide clear terminal commands to test each step.
