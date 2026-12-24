# Security backlog

A running list, kept as the platform is built, so that the Milestone 8 review (a senior
DevSecOps pass over everything) starts from known items instead of from zero.
Status: **Done** (built and tested), **Open** (not yet), with the milestone where it lands.

**Posture:** proportionate. The first clients are small, local businesses, so the target is the standard, low-cost baseline a good DevSecOps engineer would insist on (the "low-hanging fruit"), not every possible control. Expensive extras are weighed against the infrastructure budget before being added.

**Go-live gates:** **Gate A**, a focused pass at the end of Milestone 5 (items tagged M5 here, plus the Done table re-checked against the deployed system), must pass before any real client data is handled, and then only for one pilot client. **Gate B**, the full Milestone 8 review, must be complete before onboarding further clients. Milestone 6 and 7 features add their own checks as they are built.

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
| Abuse | Per-visitor rate limits on chat (20/min) and widget config (60/min): keyed by IP only so fake client names can't dodge it, bounded memory, `X-Forwarded-For` trusted only as configured, 429 with `Retry-After` | `test_ratelimit` |
| Widget on third-party sites | Shadow DOM isolation both ways; never sends credentials; every response validated at runtime; every request has a timeout; server error text never shown; brand color re-checked before use in CSS; stays invisible when misconfigured; `widget.js` served with `nosniff` | `frontend` unit tests, `frontend/e2e` (real Chrome) |
| Answer cards | Claude supplies only words. Every card is re-validated on the server (count, sizes, quantities) and again in the browser; extra arguments (`url`, `tenant_id`) are rejected; the only link card is built by the server from the client's own `https://` booking address; prices are kept only if their numbers appear in that client's own documents shown this turn; an unknown card type is dropped, never drawn | `test_cards`, `api.test`, `e2e/cards` |
| Microphone | Off by default per client; starts only on a tap; released on cancel, close and removal; no audio reaches our servers; the listening screen says the browser may use an online service | `test_widget`, `useVoice.test`, `e2e/voice` |
| Admin console | Served under a strict CSP (no inline or outside script, no framing), nosniff, no-store, no referrer, noindex; assets served only from inside the build folder (traversal tests); admin key kept in `sessionStorage` (never disk); the 3D scene frees GPU memory and respects reduced motion | `test_admin_app`, `e2e/admin-served` (real server, listens for CSP violations) |
| Admin key guessing | Wrong keys per IP per minute are limited; the lockout also refuses the correct key while active; correct requests never count | `test_admin_lockout` |
| Lead export | CSV cells starting with `=`, `+`, `-`, `@` are defused so a stranger's "name" can't run as a spreadsheet formula | `csv.test.ts`, `e2e/admin` |
| Secrets | `.env` ignored by git; staged changes scanned for keys before each commit | commit process |

## Open

| Area | Item | Lands in |
|---|---|---|
| Rate limit in production | Set `TRUSTED_PROXY_COUNT=1` behind the load balancer (0 would lump all visitors together; too high lets visitors spoof their IP). Counters live per server, so the effective limit grows with the number of tasks | M5 |
| Secrets hygiene | An old Anthropic key from a different organization was replaced. It was created with a 30-day expiry and should lapse on its own, which is accepted. Confirm it has expired before go-live | M8 check |
| Admin key in production | Locally `.env` is fine (git-ignored, only on your Mac). In production the key lives in AWS Secrets Manager, not a file: change it by updating the secret and redeploying (about two minutes). Add an optional `ADMIN_API_KEY_PREVIOUS` so a rotation has an overlap with no lockout. Generate keys with `python -c "import secrets; print(secrets.token_urlsafe(32))"` and keep them in a password manager | M5 |
| Admin auth | One static key. Consider short-lived sessions, rotation, an IP allow-list or a second factor. The dashboard is reachable by anyone who knows the URL (it needs the key to do anything) | M8 |
| Price check is by number | A card price passes if its numbers appear anywhere in that client's documents shown this turn, so a "12" meaning something else (12 oz) could let a wrong "$12" through. Cheaper than reading prices with a second model call; tighten it (require a currency sign next to the number) if a real client hits it | M8 |
| Microphone on real devices | The speech code is tested with a fake browser engine only. Run the manual checklist in `docs/widget-ui-guide.md` in Chrome, desktop Safari and iPhone Safari before offering voice to a client | before go-live |
| Creating clients | The create-or-update API replaces an existing client with the same slug; only the dashboard's form checks for duplicates. Consider a create-only endpoint | M8 |
| Client sites with a strict CSP | A client whose site sets a Content-Security-Policy must allow our domain for scripts and API calls. Document this in the install guide | M4d / M6 |
| Widget script delivery | `widget.js` has a 5-minute cache and a fixed name. Use fingerprinted file names with long caching, and consider a size budget (React is most of the 73 KB gzipped; Preact would be about a sixth) | M5 |
| Web security headers | CSP, `nosniff`, `Referrer-Policy` for the admin app and `widget.js`; HTTPS only | M4 / M5 |
| Secrets in prod | Inject from AWS Secrets Manager; rotation plan; nothing in the image or Terraform state | M5 |
| Network | RDS not publicly reachable (security group allows only the app); S3 Block Public Access; tight task security group | M5 |
| IAM | Least-privilege task role; no static AWS keys anywhere; GitHub deploys via OIDC | M5 |
| Containers | Non-root user, slim base image, minimal packages, image scanning | M5 |
| Supply chain | `pip-audit` and `npm audit` in CI (`npm audit` is clean today; the frontend has an `npm run audit` script), lockfiles, Dependabot, review install scripts (npm 11 blocks them by default; keep it that way) | M5 / M8 |
| Email | SES sender verification; SPF, DKIM and DMARC for thewebwiz.us; leave the SES sandbox | M5 |
| Privacy | Leads and chat text are personal data and pass through OpenAI and Anthropic. Needs a privacy policy, vendor terms review, retention and deletion on request | M8 |
| Prompt injection | Documents and visitor messages are untrusted. Tool scoping limits the damage; add adversarial test cases | M8 |
| Logging | Confirm logs never contain message content, keys or lead details; add log retention | M8 |
| Backups | RDS automated backups, S3 versioning, a tested restore | M5 |
| Spend protection | Spend limits in the Claude and OpenAI consoles; alert on unusual usage | M5 |
| Floods (DDoS) | NOT protected today. AWS Shield Standard (free, automatic) covers network-level attacks only. HTTP floods need an AWS WAF rate-based rule (about $6+/month; AWS changes WAF pricing on 2027-02-01, so re-check) or a free CDN in front (e.g. Cloudflare). A 0.25 vCPU task can be overwhelmed by a modest HTTP flood. Decide before go-live | M5 / M8 |
| Scripted abuse | The `Origin` header stops OTHER WEBSITES embedding a client's widget, but any script can forge it, and an IP limit is sidestepped by using many IPs. Consider a free bot challenge (e.g. Cloudflare Turnstile) in the widget, verified on the server | M8 |
| Exhausting a client's allowance | Many IPs can use up a client's monthly replies. Cost is capped by the limits, but that client's bot stops. Add owner alerts at 80% and 100% of the limit, and a per-client burst limit | M8 |
| Shared rate-limit store | In-memory counters are enough for 1 to 2 servers. If we scale out, prefer a Postgres table (no extra cost) over ElastiCache (roughly $9 to $12/month, a large share of the infrastructure budget) | when scaling |
| Billing drift | Until Milestone 6 the dashboard's plan buttons and on/off switch are manual and not connected to any billing, so they can disagree with what a client actually pays. In Milestone 6 make Stripe the source of truth (webhook-driven) and show those controls read-only for Stripe-managed clients | M6 |
| Stripe | Verify webhook signatures, idempotent handlers, never trust prices from the browser, use Stripe Checkout to keep card data out of scope | M6 |
| SSRF residual | DNS rebinding on URL ingestion (admin-only today); pin the connection to the validated IP | M8 |
