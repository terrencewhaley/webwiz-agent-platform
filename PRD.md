# Product Requirements Document (PRD): The Web Wiz Multi-Tenant AI Agent Platform

## 1. Overview & Goals
Build a multi-tenant, embeddable AI Receptionist & Lead Capture platform (`webwiz-agent-platform`) designed for small-business clients of **The Web Wiz** (`thewebwiz.us`) while doubling as a production-grade **AWS + Python MLOps/Cloud** reference architecture.

### Core Objectives
1. **Multi-Tenant Isolation:** Serve multiple small-business clients from a single Python FastAPI backend and React embeddable widget using strict `tenant_id` scoping.
2. **Document-Level RAG Memory:** Support per-source knowledge ingestion (PDF uploads stored in AWS S3, live URL scraping, and custom business rules) backed by PostgreSQL (`pgvector`).
3. **Tool-Calling Lead Conversion:** Answer visitor FAQs accurately using retrieved context and capture high-intent leads via LLM function calling, triggering instant email/SMS notifications via AWS `boto3` (SES/SNS).
4. **Production AWS Deployment:** Containerize the backend for **AWS ECS Fargate** (with RDS PostgreSQL + `pgvector`, S3, Secrets Manager, and CloudWatch) so it can later port cleanly to AWS EKS.

---

## 2. System Architecture & Tech Stack
* **Embeddable Chat Widget (`/widget`):** React 18, TypeScript, Tailwind CSS, Vite (configured in Library/IIFE mode to compile into a single `widget.js` bundle embedded via `<script data-tenant-id="..."></script>`).
* **Admin Dashboard (`/admin`):** React 18, TypeScript, Tailwind CSS (password/JWT-protected internal portal for managing tenants, uploading PDFs, crawling URLs, and viewing captured leads).
* **Backend API (`/backend`):** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.0 (async), `asyncpg`, `pgvector`, `pypdf` / `beautifulsoup4`.
* **LLM & Embeddings:** OpenAI SDK (or Anthropic SDK + OpenAI `text-embedding-3-small` 1536-dim vectors) with structured tool calling.
* **AWS Services (`boto3`):**
  * **Amazon S3:** Raw client PDF/document storage (`s3://<bucket>/<tenant_id>/<source_id>/<filename>`).
  * **Amazon RDS (PostgreSQL 16 + `pgvector`):** Relational + vector storage.
  * **Amazon SES & SNS:** Instant email/SMS lead alerts to business owners.
  * **AWS Secrets Manager:** API keys & DB credentials in production.
  * **Amazon ECR & ECS Fargate:** Serverless container deployment.

---

## 3. Database Schema (PostgreSQL + `pgvector`)

Enable extension: `CREATE EXTENSION IF NOT EXISTS vector;`

### Table 1: `tenants`
Stores client configuration, branding, and custom business rules.
* `id`: `UUID` (Primary Key, default `uuid4`)
* `slug`: `VARCHAR(64)` (Unique, Indexed — e.g., `"heritage-empowered"`, `"demo-clinic"`)
* `business_name`: `VARCHAR(255)` (Not Null)
* `system_prompt`: `TEXT` (Custom persona, tone, and hard guardrails—e.g., pricing/discount rules)
* `widget_primary_color`: `VARCHAR(16)` (Default `"#4F46E5"`)
* `welcome_message`: `TEXT` (Default `"Hi! How can I help you today?"`)
* `alert_email`: `VARCHAR(255)` (Nullable — receives SES lead notifications)
* `alert_phone`: `VARCHAR(32)` (Nullable — receives SNS SMS alerts)
* `calendar_url`: `VARCHAR(512)` (Nullable — booking link returned by tool when requested)
* `is_active`: `BOOLEAN` (Default `True`)
* `created_at`: `TIMESTAMPTZ` (Default `now()`)

### Table 2: `sources`
Tracks distinct knowledge documents per tenant so individual files/pages can be updated or deleted independently.
* `id`: `UUID` (Primary Key, default `uuid4`)
* `tenant_id`: `UUID` (Foreign Key -> `tenants.id` ON DELETE CASCADE, Indexed)
* `title`: `VARCHAR(255)` (e.g., `"2027_HBCU_Tour_Packet.pdf"`, `"Website: /tours"`)
* `source_type`: `ENUM('pdf', 'url', 'manual_rule')`
* `source_uri`: `TEXT` (S3 object key for PDFs, source URL for web pages, or null for manual rules)
* `status`: `ENUM('processing', 'ready', 'failed')` (Default `'processing'`)
* `chunk_count`: `INTEGER` (Default `0`)
* `last_synced_at`: `TIMESTAMPTZ` (Default `now()`)

### Table 3: `knowledge_chunks`
Stores chunked text and 1536-dimension embeddings scoped to both `tenant_id` and `source_id`.
* `id`: `UUID` (Primary Key, default `uuid4`)
* `tenant_id`: `UUID` (Foreign Key -> `tenants.id` ON DELETE CASCADE, Indexed)
* `source_id`: `UUID` (Foreign Key -> `sources.id` ON DELETE CASCADE, Indexed)
* `chunk_index`: `INTEGER`
* `content`: `TEXT` (Not Null)
* `embedding`: `vector(1536)` (IVFFlat or HNSW cosine index)
* `created_at`: `TIMESTAMPTZ` (Default `now()`)

### Table 4: `leads`
Stores visitor contact details captured via LLM tool calls.
* `id`: `UUID` (Primary Key, default `uuid4`)
* `tenant_id`: `UUID` (Foreign Key -> `tenants.id` ON DELETE CASCADE, Indexed)
* `visitor_name`: `VARCHAR(255)`
* `visitor_email`: `VARCHAR(255)` (Nullable)
* `visitor_phone`: `VARCHAR(64)` (Nullable)
* `inquiry_summary`: `TEXT`
* `conversation_history`: `JSONB`
* `notification_sent`: `BOOLEAN` (Default `False`)
* `created_at`: `TIMESTAMPTZ` (Default `now()`)

---

## 4. API Specification (FastAPI)

### Public Endpoints (CORS enabled for client domains; rate-limited)
1. **`GET /api/v1/widget/config/{tenant_slug}`**
   * Returns public widget config: `business_name`, `widget_primary_color`, `welcome_message`.
2. **`POST /api/v1/chat`**
   * **Request:** `{ "tenant_slug": "demo-clinic", "session_id": "uuid", "messages": [{"role": "user", "content": "..."}] }`
   * **Flow:**
     1. Resolve `tenant_id` from `tenant_slug` (reject if inactive).
     2. Embed the latest user query and run top-5 cosine similarity search on `knowledge_chunks` WHERE `tenant_id = :tenant_id`.
     3. Construct system prompt combining `tenant.system_prompt`, strict grounding instructions (never hallucinate prices/policies not in context), and retrieved chunks.
     4. Call LLM with two registered tools:
        * `capture_lead(visitor_name: str, visitor_email: str | None, visitor_phone: str | None, inquiry_summary: str)` -> Inserts row into `leads` and triggers `aws_notify.send_lead_alert()` via `boto3` (SES/SNS).
        * `get_booking_link()` -> Returns `tenant.calendar_url` if configured.
     5. Return `{ "reply": "...", "lead_captured": bool }`.

### Admin Endpoints (Protected via `Authorization: Bearer <ADMIN_JWT_TOKEN>`)
1. **`POST /api/v1/admin/login`** — Validates admin credentials and returns JWT.
2. **`GET / POST / PATCH /api/v1/admin/tenants`** — Create/update tenant settings, prompts, and alert contacts.
3. **`GET /api/v1/admin/tenants/{tenant_id}/sources`** — List all knowledge sources and sync statuses.
4. **`POST /api/v1/admin/tenants/{tenant_id}/sources/pdf`** — Multipart upload: saves raw PDF to AWS S3 (`boto3`), extracts text via `pypdf`, chunks (~500 chars, 80-char overlap), embeds, and inserts into `knowledge_chunks`.
5. **`POST /api/v1/admin/tenants/{tenant_id}/sources/url`** — Fetches URL via `httpx` + `BeautifulSoup`, cleans boilerplate tags (`nav`, `footer`, `script`), chunks, embeds, and saves.
6. **`POST /api/v1/admin/tenants/{tenant_id}/sources/rule`** — Saves raw custom rule text as a `manual_rule` source and embeds it.
7. **`DELETE / PUT /api/v1/admin/sources/{source_id}`** — Deletes `sources` row (cascading to `knowledge_chunks`) or re-syncs updated content cleanly.
8. **`GET /api/v1/admin/tenants/{tenant_id}/leads`** — Lists captured leads with conversation transcripts.

---

## 5. Weekend Build Milestones (Execution Order)
* **Milestone 1 (Local Infra & DB):** `docker-compose.yml` running `pgvector/pgvector:pg16` + FastAPI skeleton + SQLAlchemy models + Alembic migrations.
* **Milestone 2 (RAG Ingestion & `boto3` S3):** Build `rag.py` chunking/embedding pipeline and `aws_storage.py` S3 upload (with local filesystem fallback when `AWS_ENV=local`).
* **Milestone 3 (Agent Loop & `boto3` Alerts):** Build `agent.py` with OpenAI/Anthropic tool calling (`capture_lead`, `get_booking_link`) and `aws_notify.py` (SES email / SNS SMS with console log fallback locally).
* **Milestone 4 (React Widget & Admin UI):** Build `/widget` IIFE bundle (`ChatWidget.tsx`) and `/admin` source/lead manager.
* **Milestone 5 (Containerize & AWS Deploy):** Write production `backend/Dockerfile`, push to Amazon ECR, and deploy to AWS ECS Fargate connected to RDS PostgreSQL + S3.
