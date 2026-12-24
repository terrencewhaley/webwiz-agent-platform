# Production image (Milestone 5.1). Three stages, so the final image holds only what runs:
#   web      builds the widget and the admin dashboard with Node (Node is NOT in the final image)
#   deps     installs the Python dependencies into a virtualenv with uv (uv is NOT in the final image)
#   runtime  python:3.12-slim + the virtualenv + the app + the built web files, as a non-root user
#
# Build from the repository root:   docker build -t webwiz-agent-api .
# Fargate Arm (Graviton) is about 20% cheaper than Intel; build for it with --platform linux/arm64.
# (Docker on an Apple-silicon Mac does that natively. Python wheels exist for both architectures.)

# ---- 1. web: widget.js and the admin dashboard ------------------------------------------
FROM node:24-slim AS web
WORKDIR /src/frontend
# Dependencies first, so editing source code doesn't re-download them (Docker layer cache).
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# Both builds write into ../backend/app/static/ (see the vite configs).
RUN mkdir -p /src/backend/app/static && npm run build && npm run build:admin

# ---- 2. deps: Python packages -----------------------------------------------------------
FROM python:3.12-slim AS deps
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY backend/pyproject.toml backend/uv.lock ./
# --frozen: exactly the versions in uv.lock. --no-dev: no pytest/moto. The project itself is not a
# package (no build-system), so only its dependencies are installed.
RUN uv sync --frozen --no-dev --no-install-project

# ---- 3. runtime -------------------------------------------------------------------------
FROM python:3.12-slim AS runtime
# A fixed non-root user: if the app were ever compromised it can't change the system or install anything.
RUN groupadd --system --gid 10001 app && useradd --system --uid 10001 --gid app --no-create-home app
WORKDIR /app
COPY --from=deps /opt/venv /opt/venv
COPY backend/app ./app
COPY backend/alembic ./alembic
COPY backend/alembic.ini ./alembic.ini
# Replace any static files copied above with the freshly built ones.
COPY --from=web /src/backend/app/static/widget ./app/static/widget
COPY --from=web /src/backend/app/static/admin ./app/static/admin

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    APP_ENV=production
USER app
EXPOSE 8000

# Docker's own health check (ECS has its own, using /health too). Python is already here; curl isn't.
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health', timeout=2)"]

# One worker: a 0.5 GB task has no room for more, and the per-visitor rate limiter lives in memory.
# --no-proxy-headers: our own code (app/ratelimit.py) decides how far to trust X-Forwarded-For.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-proxy-headers"]
