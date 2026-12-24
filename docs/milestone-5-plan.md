# Milestone 5 plan: AWS production deployment

**Status:** decisions made (section 5). Slice 5.1 (the container image) is built and verified; 5.0 onward is waiting on your AWS login.

**Goal:** the platform running on AWS in `us-east-2`, deployed automatically from GitHub, for as close to
$30/month as the design honestly allows, and ending with **Gate A** (a focused security pass) so one friendly pilot
client can use it with real data.

**Who does what** (same split as before): Claude writes the Dockerfile, most of the Terraform, the CI workflows and the
docs. You write three Terraform pieces by hand (S3 bucket, ECR repository, Secrets Manager) because that is where the
AWS learning is, and you run the `terraform apply` commands yourself after we read the plan together.

---

## 1. The one decision that changes everything: how visitors reach the server (and what it costs)

The widget runs on clients' **https** websites, so the API must be reachable over https with a real certificate and a
stable address. A Fargate task's own IP address changes on every restart and has no certificate, so something has to sit
in front of it. That "something" is the biggest line on the bill, and the current README and PRD don't price it.

Estimated monthly cost, **us-east-2 list prices from memory; I could not check them live (your AWS login expired and the AWS
documentation tool was down). Step 5.0 verifies every number before we commit to anything.**

| Always needed | Est. per month |
|---|---|
| Fargate, 0.25 vCPU / 0.5 GB, one task running 24/7 (Arm/Graviton about $7, Intel about $9) | $7 to $9 |
| The task's public IPv4 address ($0.005 per hour, AWS now charges for every public IP) | $3.65 |
| RDS PostgreSQL `db.t4g.micro`, single-AZ, 20 GB gp3 | about $14 |
| Secrets Manager (2 secrets at $0.40), CloudWatch logs, ECR, S3, SES, DNS | $2 to $3 |
| **Subtotal, with no front door yet** | **about $27 to $30** |

| Front door option | Adds | Total | Trade-offs |
|---|---|---|---|
| **A. Application Load Balancer** (what the docs assume) | about $24 to $29 (hourly fee, usage units, and two public IPs) | **about $53 to $58** | Simplest and most standard. Free certificate. No request time limit that matters. Busts the $30 target by about $25. |
| **B. API Gateway "HTTP API" in front of the task** | about $1 per million requests | **about $28 to $31** | Stable https URL and certificate included, built-in request throttling (helps the "floods" item in the security backlog). Requests are cut off at **30 seconds**, and it needs a private link plus Cloud Map to find the task. More moving parts. |
| C. Lightsail container service | about $7 flat | about $24 | Cheapest, but it is not ECS/Fargate, so it drops the Docker + Terraform + ECS experience you want. Not recommended. |
| D. CloudFront in front of the task's public address | about $0 | about $28 | **Rejected:** CloudFront would talk to the task over plain http across the internet, so the admin key and visitors' chat would travel unencrypted on that hop. |

**My recommendation: B**, because $30 is your stated hard limit and 10+ clients is the goal. Our measured replies make one
to three Claude calls (a few seconds each), so the 30-second cutoff will rarely matter, and I would lower the production
Claude timeout to about 25 seconds so a slow reply fails cleanly instead of being cut off mid-way. **If B's limits bite**
(or you would rather have the simplest, most standard setup while you learn), **A** is the fallback and the honest cost
is about $55/month, which would mean either raising the budget or charging a bit more per plan.

Whichever you choose, one thing is the same: the task sits in a **public subnet with its own security group**, no NAT
gateway (that would add about $32/month).

## 2. Target picture (option B)

```mermaid
flowchart LR
    V[Visitor on client site] -->|https| AG["API Gateway HTTP API<br/>api.thewebwiz.us (throttled)"]
    AG -->|VPC link + Cloud Map| T["Fargate task<br/>FastAPI + widget.js + admin"]
    T --> DB[("RDS Postgres + pgvector<br/>private, same VPC")]
    T --> S3[(S3 sources)]
    T -->|alerts| SES[SES email]
    T -->|replies / embeddings| AI[Claude + OpenAI APIs]
    GH[GitHub Actions] -->|OIDC, no stored keys| ECR[(ECR image)]
    GH -->|deploy| T
```

The image holds the API plus the built widget and admin dashboard, so the same image runs on your laptop and on AWS.

## 3. Slices (we stop and verify after each, like the widget work)

**5.0 Prerequisites and verification (you, with Claude beside you)**
- Run `aws login --profile webwiz` (the session has expired).
- Confirm in AWS Settings: your **Region** (project rule says us-east-2; the new AWS setup assigns one Region per project), the
  **plan type** (a Free plan blocks some services; `aws freetier get-account-plan-state` tells us), and set a **spend limit** plus an
  **AWS Budget alert at $30**.
- Claude re-checks every price in section 1 against AWS's own pages and confirms ECS, RDS, SES, API Gateway and Cloud Map are
  available on your plan. If B's pieces are not available or cost more than expected, we pick again here, before building.
- Decide the domain plan: `api.thewebwiz.us` as a CNAME at your current DNS provider (believed to be Vercel). That avoids a $0.50/month
  Route 53 zone; the certificate is free (ACM, validated by one DNS record).

**5.1 The container image (Claude builds; works without AWS)**
- Multi-stage `Dockerfile`: a Node stage builds the widget and the admin dashboard, a Python stage installs dependencies with
  `uv` into `python:3.12-slim`, runs as a **non-root user**, with a strict `.dockerignore`.
- Build for **Arm64** (Fargate Graviton is about 20% cheaper; your Mac builds it natively and GitHub has free Arm runners).
- Verify locally: `docker build`, run it against the compose database, `curl /health`, load `/widget.js` and `/admin/`,
  check image size (target under 250 MB) and memory under load (`docker stats` must sit comfortably below 512 MB).
- Decision: database migrations run as a **one-off task before each deploy**, not at app start, so a bad migration never
  crash-loops the live service.

**5.2 Configuration and secrets (Claude plus you)**
- Production settings come from environment variables and Secrets Manager only: `APP_ENV=production`, `ADMIN_API_KEY`,
  `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `DATABASE_URL`, `TRUSTED_PROXY_COUNT=1`, `NOTIFY_BACKEND=ses`, `STORAGE_BACKEND=s3`.
- The database URL needs `ssl=require` for the async driver, because we will force TLS on RDS.
- Turn off the public API docs (`/docs`, `/openapi.json`) when `APP_ENV=production` (today they are on).
- Add `ADMIN_API_KEY_PREVIOUS` (an overlap window) so the admin key can be rotated without a lockout.
- You create the real key values yourself in the AWS console; they never pass through chat or the repo.

**5.3 Terraform foundation (about 70% Claude, about 30% you)**
- Layout: `/infra` with `main.tf`, `variables.tf`, `outputs.tf`; `*.tfstate` stays out of git (already ignored).
- **You write:** the S3 bucket (Block Public Access on, versioning on), the ECR repository (scan on push, keep only the
  last few images), the Secrets Manager shells.
- **Claude writes:** security groups, IAM roles (least privilege), CloudWatch log group with short retention (logs cost money),
  and everything in 5.4 to 5.6.
- Suggestion: keep state in an **S3 backend with locking** instead of a local file. The PRD says local, but a laptop-only state
  file is a single point of loss for your whole infrastructure. It costs pennies. Your call.
- You run `terraform plan` and `apply`; Claude reads the plan output with you first. Nothing is applied without you.

**5.4 Database (Claude writes, you apply)**
- RDS Postgres 16, `db.t4g.micro`, single-AZ, 20 GB gp3, **not publicly accessible**, only the task's security group may connect,
  encryption at rest, TLS forced, 7-day automated backups, deletion protection on.
- The migrations already run `CREATE EXTENSION vector`. A **test restore** from a backup is part of the "done" definition.

**5.5 The service and front door (Claude writes, you apply)**
- ECS cluster, task definition (0.25 vCPU / 0.5 GB, Arm), service with one task in a public subnet, secrets injected by ECS,
  health check on `/health`, plus the front door chosen in section 1 and your DNS record for `api.thewebwiz.us`.
- Verify: `curl https://api.thewebwiz.us/health`; the widget loads on a test page and chats; `/admin/` works; a forged
  `Origin` is refused; ten wrong admin keys lock out **the right visitor IP** (not the whole internet) through the front door.

**5.6 CI/CD with GitHub Actions (Claude builds)**
- On every pull request: backend tests (with a real pgvector database), typecheck, unit tests, `npm audit`, `pip-audit`.
- On merge to `main`: build the Arm image, push to ECR, run the migration task, update the ECS service, wait until healthy.
  Uses **OIDC** (GitHub proves who it is; no AWS keys stored anywhere). Dependabot on.
- Browser tests (Playwright with real Chrome) can run in CI too; we will decide based on how long they take.

**5.7 Email alerts (SES)**
- Verify `thewebwiz.us` as a sending domain (DKIM records), publish SPF and a DMARC policy, then **request production access**
  (SES starts in a sandbox that only sends to verified addresses; approval usually takes about a day, so start this early).
- Switch to `NOTIFY_BACKEND=ses`, send a real test lead alert, confirm it lands in an inbox and not in spam.

**5.8 Gate A: the focused security pass (Claude drives, you decide)**
- Re-check everything in `docs/security-backlog.md` tagged M5: trusted proxy count, secrets in production, network exposure,
  least-privilege IAM, container hardening and image scanning, supply chain checks, email authentication, backups and a tested
  restore, spend protection, HTTPS-only and security headers.
- Attack the **deployed** system the way a stranger would: forged origins, admin key guessing, another client's data, floods
  against the throttle, `/dev` and `/docs` really off.
- Result: a short pass/fail report. A pass allows **one pilot client with real data**.

## 4. Things that can go wrong (and what we do)
- **The bill surprises us.** Budget alert at $30, spend limit set in 5.0, log retention short, and `terraform destroy` removes everything.
  If we stop for a while, I will ask whether you want to tear down or keep what exists, since it keeps costing money.
- **API Gateway's 30-second limit.** Lower the Claude timeout; if real replies still hit it, fall back to option A.
- **SES stays in sandbox.** Start the request in 5.0 or 5.1, not at the end.
- **One task means a brief gap during deploys** (a few seconds to a minute). Fine for a pilot; two tasks would double the compute cost.
- **Learning curve.** This is the most AWS-heavy milestone. Each slice ends with something you can see working, and the Docker,
  Terraform and ECS pieces are exactly what makes this a strong portfolio and résumé project.

## 5. Decisions so far
1. **Front door:** verify the prices first (slice 5.0), then decide between A and B. Not decided yet.
2. **Terraform state:** in S3 (with locking). Decided.
3. **Address:** `api.thewebwiz.us`. Decided.
4. Still needed from you: run `aws login --profile webwiz` so 5.0 can start.

## 6. Progress
- **5.1 container image: done.** `Dockerfile` and `.dockerignore` at the repo root. Verified: builds for Arm64; runs as a non-root
  user (uid 10001); all six migrations run from an empty database inside the image; `/health`, `/widget.js` and `/admin/` work;
  `/dev` is hidden; admin routes refuse requests without the key; Docker's health check reports healthy; memory about 145 MB idle and
  about 156 MB after 600 requests (limit 512 MB). Image size is 310 MB, above the 250 MB goal I set, because the Python packages are
  163 MB and the base image is 101 MB. That only affects image pull time and a few cents of ECR storage, not the bill, so I left it.
- Found while building: the frontend type-check passed on your Mac only because of a stray `~/node_modules/@types/node` in your home
  folder; a clean checkout (and CI) failed. Fixed by adding `@types/node` as a real dev dependency.
