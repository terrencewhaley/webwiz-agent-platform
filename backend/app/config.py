"""Typed application settings loaded from environment variables.

Locally, values come from the repo-root `.env` (see `.env.example`). On ECS
Fargate they're injected into the task environment (Secrets Manager refs), and
boto3 picks up credentials from the IAM Task Role — no static AWS keys anywhere.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(_REPO_ROOT / ".env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "local"
    log_level: str = "INFO"
    admin_api_key: str = "change-me"

    database_url: str = "postgresql+asyncpg://webwiz:webwiz_local_pw@localhost:5432/webwiz"

    aws_region: str = "us-east-2"

    storage_backend: Literal["local", "s3"] = "local"
    local_storage_dir: str = "./local_storage"
    s3_bucket: str = "webwiz-agent-sources-prod"

    notify_backend: Literal["console", "ses"] = "console"
    ses_from_email: str = ""

    openai_api_key: str = ""
    embedding_model: str = "text-embedding-3-small"
    embedding_dim: int = 1536


@lru_cache
def get_settings() -> Settings:
    return Settings()
