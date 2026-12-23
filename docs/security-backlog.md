# Security backlog

A running list, kept as the platform is built, so that the Milestone 7 review (a senior
DevSecOps pass over everything) starts from known items instead of from zero.
Status: **Done** (built and tested), **Open** (not yet), with the milestone where it lands.

**Go-live gate:** Milestone 7 must be complete before the agent goes live (before any real client data is handled).

## Done

| Area | What | Where it's proven |
|---|---|---|
| Tenant isolation | Every query on tenant data filters by `tenant_id`, including vector search and source titles | `test_retrieval`, `test_chat`, `test_agent_loop` |
| Agent tools | Tenant is never a tool argument; extra arguments rejected; one lead per message; turn cap; per-call timeouts | `test_tools`, `test_agent_loop`, `test_llm_tools` |
| Admin access | Constant-time key comparison; weak key refused at startup outside local dev | `test_admin_sources`, `test_startup` |
| Debug tooling | `/dev` and the chat trace need `DEBUG=true` plus the admin key; app refuses to start with debug on outside local/test; error details gated the same way | `test_dev`, `test_chat`, `test_startup` |
| SSRF | URL ingestion blocks private, loopback and cloud-metadata addresses, re-checks every redirect, caps size and time | `test_units` |
| Uploads | Filenames sanitized; storage keys built from generated IDs, never user input | `test_units`, `test_admin_sources` |
| Browser access | Per-client origin allow-list; CORS only on chat and widget config, never admin; exact-origin echo; no credentials | `test_widget` |
| Output safety | Widget color validated as `#rrggbb` (it goes into CSS); dev page renders text only (no `innerHTML`) | `test_widget`, `test_dev` |
| Secrets | `.env` ignored by git; staged changes scanned for keys before each commit | commit process |

## Open

| Area | Item | Lands in |
|---|---|---|
| Abuse | Per-visitor rate limit on `/v1/chat` (a stranger can otherwise burn a client's monthly allowance) | M4a (next) |
| Secrets hygiene | An old Anthropic key from a different organization was replaced. It was created with a 30-day expiry and should lapse on its own, which is accepted. Confirm it has expired before go-live | M7 check |
| Admin auth | One static key held in the browser. Consider short-lived sessions, rotation, and an IP allow-list | M4d / M7 |
| Web security headers | CSP, `nosniff`, `Referrer-Policy` for the admin app and `widget.js`; HTTPS only | M4 / M5 |
| Secrets in prod | Inject from AWS Secrets Manager; rotation plan; nothing in the image or Terraform state | M5 |
| Network | RDS not publicly reachable (security group allows only the app); S3 Block Public Access; tight task security group | M5 |
| IAM | Least-privilege task role; no static AWS keys anywhere; GitHub deploys via OIDC | M5 |
| Containers | Non-root user, slim base image, minimal packages, image scanning | M5 |
| Supply chain | `pip-audit` and `npm audit` in CI, lockfiles, Dependabot, review install scripts (npm 11 blocks them by default; keep it that way) | M5 / M7 |
| Email | SES sender verification; SPF, DKIM and DMARC for thewebwiz.us; leave the SES sandbox | M5 |
| Privacy | Leads and chat text are personal data and pass through OpenAI and Anthropic. Needs a privacy policy, vendor terms review, retention and deletion on request | M7 |
| Prompt injection | Documents and visitor messages are untrusted. Tool scoping limits the damage; add adversarial test cases | M7 |
| Logging | Confirm logs never contain message content, keys or lead details; add log retention | M7 |
| Backups | RDS automated backups, S3 versioning, a tested restore | M5 |
| Spend protection | Spend limits in the Claude and OpenAI consoles; alert on unusual usage | M5 |
| DDoS | Decide whether AWS WAF is worth its monthly cost at this size, or rely on app-level limits | M7 |
| Stripe | Verify webhook signatures, idempotent handlers, never trust prices from the browser, use Stripe Checkout to keep card data out of scope | M6 |
| SSRF residual | DNS rebinding on URL ingestion (admin-only today); pin the connection to the validated IP | M7 |
