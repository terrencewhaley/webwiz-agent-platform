# Product Requirements Document (PRD): The Web Wiz Multi-Tenant AI Receptionist & Lead Agent

## 1. Executive Summary & Architectural Philosophy

- **Goal:** Build a reusable, multi-tenant AI receptionist and lead-capture platform for **The Web Wiz** (`thewebwiz.us`) small-business clients, while giving the founder hands-on production experience in **Python (FastAPI), PostgreSQL (`pgvector`), Docker, and AWS (`boto3`, ECS Fargate, RDS, S3, SES, Secrets Manager)**.
- **FinOps / Cost-Optimized Senior Cloud Engineer Lens:** Every architectural decision, infrastructure configuration, and code suggestion MUST prioritize lean unit economics (~$25-$30/month total AWS spend across 10+ clients):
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
4. **Milestone 4 — Embeddable React Widget & Admin UI:** Build Shadow DOM `<script>` chat widget + lightweight admin dashboard for managing tenants and syncing sources.
5. **Milestone 5 — Production Dockerfile & AWS ECS Fargate Deployment:** Multi-stage lean Dockerfile, ECR push, RDS `db.t4g.micro` setup, IAM Task Role, and cost-optimized ECS Fargate deployment guide/IaC.

6. **Milestone 6 — Billing & Online Purchase (Stripe):** Stripe subscriptions for the Starter / Growth / Pro plans, with each plan setting the tenant's `monthly_reply_limit`. Webhook-driven activation and deactivation (`is_active`), a customer billing portal, and a purchase flow on `thewebwiz.us` that creates the tenant. **Stripe becomes the source of truth** for a subscribed client's plan and paid status: webhooks set `monthly_reply_limit` and `is_active`, and the dashboard shows those as managed by Stripe (read-only, with a link to the subscription) so the two can't drift apart. Manual control stays only for clients not billed through Stripe (free pilots, comped accounts). Checkout method, tax, trial and refund terms are decided when this milestone starts.
7. **Milestone 7 — DevSecOps Security Review:** Once everything above is built, review the whole platform as a senior DevSecOps engineer: threat model, authentication and secrets, tenant isolation, injection / SSRF / prompt-injection, dependency and container scanning, IAM least privilege, logging and PII handling, CI/CD supply chain, and Stripe webhook handling. Produces a findings report and fixes. Open items accumulate in `docs/security-backlog.md` as the platform is built. **Gate: this milestone must be completed before the agent goes live (before any real client data is handled).**

### Infrastructure as Code (Terraform — Milestone 5 Only)

- **Trigger Condition:** Do **NOT** generate or apply Terraform configurations until Milestones 1–4 are built, verified, and passing locally in Docker.
- **Directory & State:** Place all Terraform files in `/infra` (`main.tf`, `variables.tf`, `outputs.tf`) using a local `terraform.tfstate` file (ensure `*.tfstate*` and `.terraform/` are added to `.gitignore`).
- **Managed Resources (`us-east-2`):** Provision the S3 bucket (`webwiz-agent-sources-prod` with Block Public Access enabled), RDS PostgreSQL (`db.t4g.micro`, Single-AZ, 20 GB gp3), ECR repository (`webwiz-agent-api`), Secrets Manager shell (`webwiz/agent/prod`), least-privilege IAM ECS Task Role (`s3:*` on bucket, `ses:SendEmail`, `secretsmanager:GetSecretValue`), and ECS Fargate cluster/service (`0.25 vCPU / 0.5 GB`).
- **FinOps Guardrails:** Strictly prohibit NAT Gateways (`assign_public_ip = true` in default VPC public subnets with tight Security Groups), Multi-AZ RDS, or static IAM access keys in `.tf` files.
- **Container Hardening:** Use a multi-stage `Dockerfile` (`python:3.12-slim`) running as a non-root user with a strict `.dockerignore`.
- **CI/CD Pipeline (`.github/workflows/deploy.yml`):** Configure GitHub Actions to run `pytest`, build/push the image to ECR in `us-east-2` via AWS IAM OIDC (no static AWS keys), and force a new ECS Fargate deployment on merges to `main`.
