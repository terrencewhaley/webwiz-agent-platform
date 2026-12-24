"""Typed application settings loaded from environment variables.

Locally, values come from the repo-root `.env` (see `.env.example`). On ECS
Fargate they're injected into the task environment (Secrets Manager refs), and
boto3 picks up credentials from the IAM Task Role — no static AWS keys anywhere.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "local"
    log_level: str = "INFO"
    admin_api_key: str = "change-me"
    # Key rotation without a lockout: during a change, put the OLD key here and the NEW one in
    # ADMIN_API_KEY. Both work until you clear this and redeploy (see docs/milestone-5-plan.md).
    admin_api_key_previous: str = ""

    database_url: str = "postgresql+asyncpg://webwiz:webwiz_local_pw@localhost:5432/webwiz"

    aws_region: str = "us-east-2"

    storage_backend: Literal["local", "s3"] = "local"
    local_storage_dir: str = "./local_storage"
    s3_bucket: str = "webwiz-agent-sources-prod"

    notify_backend: Literal["console", "ses"] = "console"
    ses_from_email: str = ""

    # openai -> real embeddings | fake -> deterministic hash vectors (tests/offline dev)
    embedding_backend: Literal["openai", "fake"] = "openai"
    openai_api_key: str = ""
    embedding_model: str = "text-embedding-3-small"
    embedding_dim: int = 1536

    # Chat replies (Milestone 3). The model is a plain setting so switching size
    # (Haiku / Sonnet / Opus) to trade cost against quality is a one-line change.
    anthropic_api_key: str = ""
    chat_model: str = "claude-opus-5-5"

    # Dev tools: the /dev console and the "trace" attached to /v1/chat responses.
    # Off unless DEBUG=true. main.py refuses to start with it on outside local/test.
    debug: bool = False
    # Let Claude call tools (capture_lead, get_booking_link). Turn this on once you
    # have implemented generate_reply_with_tools() in llm.py.
    enable_tools: bool = False

    # Longest one Claude call may take before it is abandoned.
    # Bounds how long a visitor's chat can hang if the API stalls.
    claude_timeout_s: float = 60.0

    # Retries for transient Claude / OpenAI failures (see app/retry.py): exponential backoff
    # with jitter, capped by attempts AND a total time budget so a visitor never waits long.
    llm_max_attempts: int = Field(default=3, ge=1, le=6)
    llm_retry_base_delay_s: float = Field(default=0.5, ge=0)
    llm_retry_max_delay_s: float = Field(default=4.0, ge=0)
    llm_retry_budget_s: float = Field(default=20.0, ge=0)

    # Most Claude round trips one visitor message may use (search, lead, answer...).
    # A hard cap on latency and runaway token spend.
    max_agent_turns: int = 4

    # Public-endpoint abuse limits, per visitor IP address per minute (see app/ratelimit.py).
    chat_rate_limit_per_minute: int = Field(default=20, ge=1)
    widget_config_rate_limit_per_minute: int = Field(default=60, ge=1)
    # How many proxies (the AWS load balancer) sit in front of this server. 0 locally.
    # In production set it to 1: the real visitor IP is then read from X-Forwarded-For.
    # Wrong in either direction is unsafe: too high lets visitors spoof their IP; 0 behind
    # a load balancer makes every visitor look like the same address.
    trusted_proxy_count: int = Field(default=0, ge=0, le=5)

    # Wrong admin keys allowed per visitor IP per minute before that IP is locked out for the
    # rest of the window (even a correct key is refused while locked out).
    admin_auth_failures_per_minute: int = Field(default=10, ge=1)

    # Ingestion guardrails
    max_upload_mb: int = 10
    url_fetch_timeout_s: float = 10.0
    url_fetch_max_mb: int = 5

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def url_fetch_max_bytes(self) -> int:
        return self.url_fetch_max_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
