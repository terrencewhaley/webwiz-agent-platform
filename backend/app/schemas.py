"""Pydantic request/response models for the admin API.

FastAPI validates incoming JSON against these automatically (422 on mismatch)
and uses them to generate the OpenAPI docs at /docs.
"""

import uuid
from datetime import datetime
from typing import Annotated
from urllib.parse import urlsplit

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, StringConstraints, field_validator

MAX_STARTERS = 3  # tap-to-ask questions on the widget's opening screen
MAX_STARTER_LENGTH = 60

Slug = Annotated[
    str, StringConstraints(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", min_length=2, max_length=100)
]
HexColor = Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")]
Email = Annotated[
    str, StringConstraints(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255)
]


# --- Tenants -------------------------------------------------------------------


class TenantUpsert(BaseModel):
    # `examples` is what the /docs "Try it out" box pre-fills. Without it,
    # Swagger invents placeholders like "string" that this API rejects.
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "slug": "acme-dental",
                    "business_name": "Acme Dental",
                    "alert_email": "owner@acmedental.example",
                    "system_prompt": "You are a friendly, concise receptionist for Acme Dental.",
                    "allowed_origins": ["https://acmedental.example"],
                }
            ]
        }
    )

    slug: Slug
    business_name: str = Field(min_length=1, max_length=255)
    system_prompt: str = Field(default="", max_length=20_000)
    alert_email: Email
    alert_phone: str | None = Field(default=None, max_length=50)
    calendar_url: AnyHttpUrl | None = None
    allowed_origins: list[str] = Field(default_factory=list, max_length=20)
    monthly_reply_limit: int = Field(default=1000, ge=0, le=1_000_000)
    welcome_message: str = Field(default="Hi! How can I help you today?", min_length=1, max_length=500)
    # Strictly #rrggbb: the widget puts this into CSS, so nothing else may get through.
    theme_color: HexColor = "#2563eb"
    voice_enabled: bool = False  # microphone button; the client opts in
    # Tap-to-ask questions on the opening screen (max 3). Empty = the widget's built-in three.
    starter_prompts: list[str] = Field(default_factory=list, max_length=10)  # blanks are dropped; 3 are kept
    is_active: bool = True  # False switches the client's bot off (e.g. unpaid invoice)

    @field_validator("starter_prompts")
    @classmethod
    def _tidy_starters(cls, prompts: list[str]) -> list[str]:
        """Trim, drop blanks and repeats, and keep each one a short single line.

        Each chip is later sent as the visitor's own message when tapped, and drawn as plain
        text, so there is nothing to execute; the limits just keep the chips tidy.
        """
        cleaned: list[str] = []
        for raw in prompts:
            text = raw.strip()
            if not text:
                continue
            if len(text) > MAX_STARTER_LENGTH:
                raise ValueError(f"Each starter question must be {MAX_STARTER_LENGTH} characters or fewer")
            if any(ord(ch) < 32 or ord(ch) == 127 for ch in text):
                raise ValueError("Starter questions must be a single line of plain text")
            if text.lower() not in (c.lower() for c in cleaned):
                cleaned.append(text)
        if len(cleaned) > MAX_STARTERS:
            raise ValueError(f"At most {MAX_STARTERS} starter questions")
        return cleaned

    @field_validator("allowed_origins")
    @classmethod
    def _normalize_origins(cls, origins: list[str]) -> list[str]:
        """Browsers send Origin as `scheme://host[:port]` — no path, no trailing slash.

        Normalizing here means the exact-match check in Milestone 3 can't be
        defeated by `https://Example.com/` vs `https://example.com`.
        """
        cleaned: list[str] = []
        for raw in origins:
            parts = urlsplit(raw.strip())
            if parts.scheme not in ("http", "https") or not parts.hostname:
                raise ValueError(f"Invalid origin {raw!r}; expected e.g. https://example.com")
            if parts.path not in ("", "/") or parts.query or parts.fragment:
                raise ValueError(f"Origin {raw!r} must not include a path or query")
            origin = f"{parts.scheme}://{parts.hostname.lower()}"
            if parts.port:
                origin += f":{parts.port}"
            if origin not in cleaned:
                cleaned.append(origin)
        return cleaned


class TenantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)  # build from ORM objects

    id: uuid.UUID
    slug: str
    business_name: str
    system_prompt: str
    alert_email: str
    alert_phone: str | None
    calendar_url: str | None
    allowed_origins: list[str]
    is_active: bool
    monthly_reply_limit: int
    welcome_message: str
    theme_color: str
    voice_enabled: bool
    starter_prompts: list[str]
    created_at: datetime


# --- Sources -------------------------------------------------------------------


class UrlSourceIn(BaseModel):
    # No source_id in the example on purpose: Swagger would otherwise fill in a
    # fake one, and the server would answer "Source not found".
    model_config = ConfigDict(
        json_schema_extra={"examples": [{"url": "https://example.com/faq", "title": "Homepage FAQ"}]}
    )

    url: AnyHttpUrl
    title: str | None = Field(default=None, max_length=255)
    source_id: uuid.UUID | None = Field(
        default=None, description="Pass an existing source_id to re-sync it in place"
    )


class RuleSourceIn(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {"title": "Hours", "content": "Open Monday to Friday, 9am to 5pm. Closed weekends."}
            ]
        }
    )

    title: str = Field(min_length=1, max_length=255)
    content: str = Field(min_length=1, max_length=200_000)
    source_id: uuid.UUID | None = Field(
        default=None, description="Pass an existing source_id to re-sync it in place"
    )


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    title: str
    source_type: str
    s3_key: str | None
    source_url: str | None
    last_synced_at: datetime | None


class SourceListItem(SourceOut):
    chunk_count: int


class SourceDetail(SourceOut):
    raw_text: str
    chunk_count: int


class IngestResult(BaseModel):
    source: SourceOut
    chunk_count: int
    created: bool


# --- Widget (public) ----------------------------------------------------------


class WidgetConfig(BaseModel):
    """What the embeddable widget may know about a client. Nothing private."""

    business_name: str
    welcome_message: str
    theme_color: str
    voice_enabled: bool
    starter_prompts: list[str]


# --- Admin reports ------------------------------------------------------------


class LeadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    visitor_name: str
    visitor_contact: str
    inquiry_summary: str | None
    intent: str
    urgency: str
    notified_via_aws: bool
    created_at: datetime


class MonthUsage(BaseModel):
    month: str  # "2026-12" (UTC)
    replies: int
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float
    unpriced_replies: int  # replies from a model missing from app/pricing.py


class UsageSummary(BaseModel):
    tenant_id: uuid.UUID
    monthly_reply_limit: int
    months: list[MonthUsage]  # newest first; always includes the current month
