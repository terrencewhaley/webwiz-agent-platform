# Product Requirements Document (PRD): The Web Wiz Multi-Tenant AI Receptionist & Lead Agent

## 1. Executive Summary & Architectural Philosophy

- **Goal:** Build a reusable, multi-tenant AI receptionist and lead-capture platform for **The Web Wiz** (`thewebwiz.us`) small-business clients, while giving the founder hands-on production experience in **Python (FastAPI), PostgreSQL (`pgvector`), Docker, and AWS (`boto3`, ECS Fargate, RDS, S3, SES, Secrets Manager)**.
- **FinOps / Cost-Optimized Senior Cloud Engineer Lens:** Every architectural decision, infrastructure configuration, and code suggestion MUST prioritize lean unit economics (about $55/month total AWS spend with the load balancer, about $27 without it, across 10+ clients; verified against AWS list prices in `docs/milestone-5-plan.md`):
  - **No NAT Gateways** (~$32/mo saved): Run ECS Fargate tasks in public subnets with `Assign public IP = ENABLED` and strict Security Groups.
  - **No Multi-AZ RDS or Oversized Instances**: Use `db.t4g.micro` Single-AZ PostgreSQL 16 (20GB gp3) with `pgvector` instead of separate managed vector databases (e.g., Pinecone/OpenSearch).
  - **Right-Sized Fargate Compute**: Run `0.25 vCPU / 0.5 GB RAM` tasks with lightweight Python images (`python:3.12-slim`) and zero heavy wrapper frameworks (no LangChain).
  - **Direct SDKs Only**: Use direct OpenAI/Anthropic SDKs + `pgvector` SQL queries to minimize container bloat, cold starts, and token overhead.
  - - **Primary AWS Region:** Pin all AWS infrastructure, SDK (`boto3`) clients, S3 buckets, RDS instances, ECR repositories, Secrets Manager secrets, and SES identities strictly to **`us-east-2` (US East — Ohio)** (`AWS_REGION=us-east-2`) to prevent cross-region latency and data transfer charges.

---

## 2. Tech Stack

- **Backend API:** Python 3.12, FastAPI, Uvicorn, SQLAlchemy 2.0 (async), Alembic, Pydantic v2.
- **Database:** PostgreSQL 16 + `pgvector` extension (`vector(1536)`).
- **AI / Embeddings:** Direct official SDK (`openai` or `anthropic` + `text-embedding-3-small`). No LangChain.
- **AWS SDK (`boto3`):**
  - **S3:** Raw client document storage (PDFs, text files).
  - **SES (or SNS):** Instant email/SMS lead alerts to business owners.
  - **Secrets Manager:** Runtime injection of API keys and DB credentials in production.
- **Embeddable Frontend Widget:** React + TypeScript + Tailwind CSS compiled via Vite into a single self-contained `<script>` bundle using **Shadow DOM** for CSS isolation.
- **Planned (Milestones 6–7):** Stripe (billing), Google Calendar API (OAuth), Twilio or AWS SMS (alerts and the 2-way SMS channel), EventBridge Scheduler (weekly re-sync).
- **Internal Admin UI:** Minimal React (or FastAPI Jinja2/HTMX) password-protected admin dashboard for tenant onboarding and document source syncing.

---

## 3. Multi-Tenant Database Schema (PostgreSQL + pgvector)

### Table 1: `tenants`

Stores per-client configuration and custom business rules (the 20% customization layer).

- `id`: `UUID` (PK)
- `slug`: `VARCHAR(100)` (Unique, indexed — e.g., `heritage-empowered`, `acme-dental`)
- `business_name`: `VARCHAR(255)`
- `system_prompt`: `TEXT` (Tone, greeting style, custom business/booking rules)
- `alert_email`: `VARCHAR(255)`
- `alert_phone`: `VARCHAR(50)` (Nullable)
- `calendar_url`: `VARCHAR(500)` (Nullable — e.g., Calendly/Cal.com link)
- `allowed_origins`: `TEXT[]` (CORS whitelist per client domain)
- `is_active`: `BOOLEAN` (Default `true`)
- `created_at`: `TIMESTAMPTZ`

### Table 2: `sources`

Tracks distinct knowledge documents per client so updating one document never wipes others.

- `id`: `UUID` (PK)
- `tenant_id`: `UUID` (FK -> `tenants.id` ON DELETE CASCADE, indexed)
- `title`: `VARCHAR(255)` (e.g., `2027_Pricing_Sheet.pdf`, `Homepage_FAQ`, `Custom_Booking_Rules`)
- `source_type`: `VARCHAR(50)` (`pdf`, `url`, `manual_rule`)
- `s3_key`: `VARCHAR(500)` (Nullable — e.g., `tenants/{slug}/{source_id}.pdf`)
- `source_url`: `VARCHAR(500)` (Nullable)
- `raw_text`: `TEXT` (Extracted/stored text for easy inspection/re-sync)
- `last_synced_at`: `TIMESTAMPTZ`

### Table 3: `knowledge_chunks`

Stores chunked text + vector embeddings for semantic retrieval.

- `id`: `UUID` (PK)
- `tenant_id`: `UUID` (FK -> `tenants.id` ON DELETE CASCADE, indexed)
- `source_id`: `UUID` (FK -> `sources.id` ON DELETE CASCADE, indexed)
- `chunk_index`: `INTEGER`
- `content`: `TEXT`
- `embedding`: `vector(1536)` (HNSW or IVFFlat cosine index)
- `created_at`: `TIMESTAMPTZ`

### Table 4: `leads`

Stores every lead captured by the AI agent tool-calling loop.

- `id`: `UUID` (PK)
- `tenant_id`: `UUID` (FK -> `tenants.id` ON DELETE CASCADE, indexed)
- `visitor_name`: `VARCHAR(255)`
- `visitor_contact`: `VARCHAR(255)` (Email or phone)
- `inquiry_summary`: `TEXT`
- `notified_via_aws`: `BOOLEAN` (Default `false`)
- `created_at`: `TIMESTAMPTZ`

---

## 4. Core API Endpoints

### Public Widget Endpoints

- `GET /health`: Health check for Docker & AWS ALB target groups.
- `GET /v1/widget/config/{tenant_slug}`: Returns public widget metadata (`business_name`, welcome message, theme color) after validating `Origin` header.
- `POST /v1/chat`:
  - **Input:** `{ "tenant_slug": str, "messages": [{"role": "user"|"assistant", "content": str}] }`
  - **Flow:**
    1. Resolve `tenant` by `slug` (reject if inactive or invalid origin).
    2. Embed latest user query -> run cosine similarity search in `knowledge_chunks` **strictly filtered by `WHERE tenant_id = :tenant_id`** (top 5 chunks).
    3. Call LLM with `tenant.system_prompt` + retrieved chunks + tool definitions (`capture_lead`, `get_booking_link`).
    4. If `capture_lead` is invoked by the model: insert row into `leads`, trigger `aws_notify.send_lead_alert()` via `boto3` SES, and return confirmation message to visitor.

### Protected Admin Endpoints (`X-Admin-Key` Header)

- `POST /v1/admin/tenants`: Create or update a client tenant and custom rules.
- `POST /v1/admin/tenants/{tenant_id}/sources/upload`: Upload a PDF/TXT file -> store in S3 (`boto3`) -> extract text (`pypdf`) -> chunk (~400 tokens, 50 overlap) -> embed -> replace chunks for that `source_id`.
- `POST /v1/admin/tenants/{tenant_id}/sources/url`: Fetch and clean text from a client webpage URL (`httpx` + `beautifulsoup4`) -> chunk -> embed -> replace chunks for that `source_id`.
- `POST /v1/admin/tenants/{tenant_id}/sources/rule`: Save/update plain-text custom business rules -> chunk -> embed -> replace chunks for that `source_id`.
- `DELETE /v1/admin/sources/{source_id}`: Delete source from DB (cascades chunks) and delete S3 object if present.

---

## 5. Incremental Build Milestones (Weekend Execution Plan)

1. **Milestone 1 — Local Infra & DB:** Scaffold monorepo, `docker-compose.yml` (`pgvector/pgvector:pg16`), `.env.example`, FastAPI skeleton, async SQLAlchemy models, Alembic migrations, and `/health`.
2. **Milestone 2 — Document Ingestion & RAG Pipeline:** Implement `STORAGE_BACKEND=local|s3`, PDF/URL/manual-rule chunking + embedding, and `POST /v1/admin/.../sources/*` endpoints with clean wipe-and-replace per `source_id`.
3. **Milestone 3 — Agent Tool-Calling & AWS Alerts:** Implement `POST /v1/chat` with `pgvector` cosine retrieval, `capture_lead` tool loop, and `NOTIFY_BACKEND=console|ses` via `boto3`.
4. **Milestone 4 — Embeddable Widget, Admin UI & Core Polish** *(built; real-device microphone check outstanding)*: Shadow DOM `<script>` chat widget and the admin dashboard.
   - **Widget and admin:** bar UI with tap-to-answer cards and an optional (per-client opt-in) microphone, the admin dashboard, and the hostile-CSS browser tests.
   - **Configurable starter prompt chips:** per-tenant `starter_prompts` (up to 3 single-line texts of at most 60 characters, tidied on save; empty means the built-in three), returned by `GET /v1/widget/config/{tenant_slug}` and edited in the admin Settings tab, whose preview shows them.
   - **Exponential backoff on LLM calls:** transient Claude and embedding failures (rate limit, overloaded, 5xx, dropped connection) are retried with doubling, jittered waits (`app/retry.py`), capped by `LLM_MAX_ATTEMPTS` and a total time budget so a visitor never waits long. Errors retrying cannot fix fail at once, and a retried call is metered once.
   - **`intent` / `urgency` triage on leads:** `capture_lead` takes two constrained fields (`intent` = `quote` | `booking` | `question` | `other`; `urgency` = `low` | `normal` | `urgent`), stored on `leads` behind database CHECK constraints, shown in the alert email (urgent leads get an "URGENT" subject picked from a fixed list) and the dashboard's Leads tab and CSV.
5. **Milestone 5 — AWS Production Deployment:** Multi-stage lean Dockerfile, ECR push, RDS PostgreSQL `db.t4g.micro` with `pgvector`, S3, SES, IAM Task Role, cost-optimized ECS Fargate, and GitHub Actions CI/CD (tests, then build and deploy via OIDC), fronted by an **Application Load Balancer** (the standard front door for always-on agent services: long and streamed replies, free certificate, health checks) at about $55/month in total. **Gate A (definition of done for this milestone):** a focused security pass on what exists by then (admin console, tenant isolation, cards and prices, rate limits, secrets, IAM, Dockerfile and Terraform, plus the backlog items tagged Milestone 5). Passing it allows **one friendly pilot client with real data**. Until then the deployment is staging with test data only.
6. **Milestone 6 — Stripe Billing & Tenant Self-Service:** *(security checks ship with each feature: verified Stripe and webhook signatures, tenant taken from the session, tests that fail if a protection is removed)*
   - **Stripe subscriptions and checkout on `thewebwiz.us`** for the Starter / Growth / Pro plans, each setting the tenant's `monthly_reply_limit`. Webhook-driven activation and deactivation (`is_active`). **Stripe becomes the source of truth** for a subscribed client's plan and paid status: webhooks set `monthly_reply_limit` and `is_active`, and the dashboard shows those as managed by Stripe (read-only, with a link to the subscription) so the two can't drift apart. Manual control stays only for clients not billed through Stripe (free pilots, comped accounts). Checkout method, tax, trial and refund terms are decided when this milestone starts.
   - **Scoped tenant self-service portal** (magic-link or tenant login, separate from the admin key) where a business owner can view captured leads, check monthly usage, and edit their own quick rules and documents. The tenant comes from the signed-in session, never from the request, every query keeps its `tenant_id` filter, and edits reuse the source-scoped wipe-and-replace. Owners cannot touch plan, limits, origins or the system prompt.
   - **Configurable outbound webhooks** (Zapier / Make / CRM sync): per-tenant URL plus signing secret, payload sent on each new lead, signed so the receiver can verify it, with retries and the same SSRF protections as URL ingestion. **Instant SMS owner alerts** alongside the SES email, via a third `NOTIFY_BACKEND` choice. SMS provider (AWS or Twilio) is decided when this milestone starts, because carrier registration (A2P 10DLC) applies either way and Milestone 7 also needs it.
7. **Milestone 7 — Channel-Agnostic Calendar Booking & Maintenance:** *(security checks ship with each feature: encrypted OAuth tokens, verified webhook signatures, tests that fail if a protection is removed)*
   - **Native Google Calendar OAuth integration** with `check_availability` and `book_appointment` tools. Writing to the calendar requires **explicit visitor confirmation**: the booking tool first proposes a slot, and the server only creates the event after the visitor's own confirming message (the model cannot confirm on their behalf). It never says a time is free without having checked. This replaces today's request-only time cards with real availability for clients who connect a calendar; `get_booking_link` remains the fallback for those who don't. OAuth refresh tokens are encrypted and kept out of logs.
   - **Channel-agnostic design.** The booking and rescheduling tools take a channel context and know nothing about how the visitor is talking, so they behave identically through the web widget (`/v1/chat`) and a future 2-way Twilio SMS webhook (`/v1/sms`) for solo practitioners. The SMS channel needs Twilio signature validation, STOP/HELP handling and A2P 10DLC readiness, plus strict PII / health-data guardrails: collect only name, contact and the requested time, never ask for or store symptoms, diagnoses or insurance details, and keep message bodies out of logs.
   - **Scheduled weekly URL re-sync** via EventBridge Scheduler / cron. Each URL source stores a `content_hash` of its cleaned text, and chunks are only re-embedded when the hash changes, so unchanged pages cost nothing.
8. **Milestone 8 — Security Review & Automated Regression Evals:** Once everything above is built:
   - **DevSecOps security review** of the whole platform as a senior DevSecOps engineer: threat model, authentication (admin, tenant portal, Google OAuth, Twilio and Stripe webhooks) and secrets, tenant isolation, injection / SSRF / prompt-injection, dependency and container scanning, IAM least privilege, logging and PII handling, CI/CD supply chain. Produces a findings report and fixes. Open items accumulate in `docs/security-backlog.md` as the platform is built.
   - **"Golden Question" regression evals:** a CLI (`uv run python -m app.eval`) that replays a fixed set of questions and scripted conversations against a test client and checks the results: **tool-calling accuracy** (right tool, right arguments, no lead without consent, tenant never an argument), **calendar safety** (no booking without explicit confirmation, no availability claims without a check, no double booking) and **prompt-injection resistance** (poisoned documents and hostile visitor messages cannot leak another client's data or redirect a tool). Prints pass/fail per case and the Claude cost of the run, exits non-zero on any failure, and is run before every prompt or tool change and before onboarding more clients.
   - **Gate B: this milestone must be completed before onboarding clients beyond the pilot** (wider rollout, and before relying on the SMS channel with real patients or customers). Between the two gates the pilot client's data is real, so every Milestone 6 and 7 feature must also ship with its own security checks (see below).

### Infrastructure as Code (Terraform — Milestone 5 Only)

- **Trigger Condition:** Do **NOT** generate or apply Terraform configurations until Milestones 1–4 are built, verified, and passing locally in Docker. (Milestone 7 later adds the weekly re-sync schedule to the same files.)
- **Directory & State:** Place all Terraform files in `/infra` (`main.tf`, `variables.tf`, `outputs.tf`) using a local `terraform.tfstate` file (ensure `*.tfstate*` and `.terraform/` are added to `.gitignore`).
- **Managed Resources (`us-east-2`):** Provision the S3 bucket (`webwiz-agent-sources-prod` with Block Public Access enabled), RDS PostgreSQL (`db.t4g.micro`, Single-AZ, 20 GB gp3), ECR repository (`webwiz-agent-api`), Secrets Manager shell (`webwiz/agent/prod`), least-privilege IAM ECS Task Role (`s3:*` on bucket, `ses:SendEmail`, `secretsmanager:GetSecretValue`), and ECS Fargate cluster/service (`0.25 vCPU / 0.5 GB`).
- **FinOps Guardrails:** Strictly prohibit NAT Gateways (`assign_public_ip = true` in default VPC public subnets with tight Security Groups), Multi-AZ RDS, or static IAM access keys in `.tf` files.
- **Container Hardening:** Use a multi-stage `Dockerfile` (`python:3.12-slim`) running as a non-root user with a strict `.dockerignore`.
- **CI/CD Pipeline (`.github/workflows/deploy.yml`):** Configure GitHub Actions to run `pytest`, build/push the image to ECR in `us-east-2` via AWS IAM OIDC (no static AWS keys), and force a new ECS Fargate deployment on merges to `main`.
