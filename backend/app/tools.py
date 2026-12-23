"""Tools Claude can use during a chat: search the docs, save a lead, share the booking link.

Claude never touches the database itself. It asks for a tool by name with JSON
arguments, our code runs it (against this one tenant only), and the result goes
back to Claude.

Two rules keep this safe:
  * The tenant is NEVER an argument. `run_tool` is handed the tenant by the chat
    route, and every argument model forbids extra fields, so Claude can't pass a
    `tenant_id` (or anything else we didn't define) even if a document tells it to.
  * Each tool's JSON schema (what Claude sees) is generated from the same Pydantic
    model that validates the arguments (what we enforce), so the two can't drift.
"""

import logging
from collections.abc import Awaitable, Callable
from typing import Any

import openai
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.embeddings import EmbeddingConfigError, get_embedder
from app.models import Lead, Tenant
from app.notify import get_notifier
from app.retrieval import TOP_K, search_chunk_hits

log = logging.getLogger(__name__)


class ToolError(Exception):
    """A tool couldn't do its job. The message is shown to Claude, so keep it useful."""


class _Args(BaseModel):
    """Base for tool arguments: no extra fields allowed, whitespace trimmed first."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SearchDocsArgs(_Args):
    query: str = Field(
        min_length=1,
        max_length=500,
        description="What to look up, in a few specific words (e.g. 'Saturday hours').",
    )


class CaptureLeadArgs(_Args):
    visitor_name: str = Field(min_length=1, max_length=255, description="The visitor's name")
    visitor_contact: str = Field(
        min_length=3, max_length=255, description="Their email address or phone number"
    )
    inquiry_summary: str = Field(
        min_length=1, max_length=2000, description="One or two sentences on what they want"
    )

    @field_validator("visitor_contact")
    @classmethod
    def _looks_reachable(cls, value: str) -> str:
        digits = sum(ch.isdigit() for ch in value)
        if "@" not in value and digits < 7:
            raise ValueError("must be an email address or a phone number")
        return value


class NoArgs(_Args):
    pass


def _strip_titles(node: Any) -> Any:
    """Pydantic adds a "title" to every field; Claude doesn't need them."""
    if isinstance(node, dict):
        return {k: _strip_titles(v) for k, v in node.items() if k != "title"}
    if isinstance(node, list):
        return [_strip_titles(v) for v in node]
    return node


def _definition(name: str, description: str, args: type[BaseModel]) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "input_schema": _strip_titles(args.model_json_schema()),
    }


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    _definition(
        "search_tenant_docs",
        "Look up information in this business's own documents (hours, prices, services, "
        "policies). Use it when the business information you were given doesn't answer the "
        "visitor's question, before saying you don't know.",
        SearchDocsArgs,
    ),
    _definition(
        "capture_lead",
        "Save the visitor's contact details so the business owner can follow up. Only call "
        "this once the visitor has clearly given their name AND a way to reach them (email "
        "or phone) and has agreed to be contacted.",
        CaptureLeadArgs,
    ),
    _definition(
        "get_booking_link",
        "Get the link where the visitor can book an appointment online.",
        NoArgs,
    ),
]


def _validate[M: BaseModel](model: type[M], tool: str, arguments: object) -> M:
    """Parse Claude's arguments, turning any problem into a message Claude can act on."""
    if not isinstance(arguments, dict):
        raise ToolError(f"Arguments for {tool} must be a JSON object. Try again.")
    try:
        return model.model_validate(arguments)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(map(str, e['loc'])) or 'arguments'}: {e['msg']}" for e in exc.errors()
        )
        raise ToolError(f"Invalid arguments for {tool} ({problems}). Fix them and try again.") from exc


async def _search_docs(session: AsyncSession, tenant: Tenant, arguments: object) -> dict:
    args = _validate(SearchDocsArgs, "search_tenant_docs", arguments)
    try:
        [vector] = await get_embedder().embed([args.query])
    except (EmbeddingConfigError, openai.OpenAIError) as exc:
        log.warning("search_tenant_docs couldn't embed the query: %s", exc)
        raise ToolError("Search is temporarily unavailable. Answer from what you already have.") from exc

    hits = await search_chunk_hits(session, tenant.id, vector, TOP_K)  # tenant from the server
    if not hits:
        return {
            "results": [],
            "note": "No information found. Tell the visitor you don't have that "
            "information and offer to take their contact details.",
        }
    return {
        "results": [
            {"source": h.source_title, "text": h.content, "similarity": round(h.similarity, 3)}
            for h in hits
        ]
    }


async def _capture_lead(session: AsyncSession, tenant: Tenant, arguments: object) -> dict:
    args = _validate(CaptureLeadArgs, "capture_lead", arguments)
    lead = Lead(
        tenant_id=tenant.id,  # always this chat's tenant, never taken from Claude's arguments
        visitor_name=args.visitor_name,
        visitor_contact=args.visitor_contact,
        inquiry_summary=args.inquiry_summary,
    )
    session.add(lead)
    await session.flush()

    channel: str | None = None
    try:
        channel = await get_notifier().send_lead_alert(tenant, lead)
    except Exception:  # the lead is saved either way; a failed email must not lose it
        log.exception("Lead %s saved but the alert failed to send", lead.id)
    lead.notified_via_aws = channel == "ses"
    await session.commit()
    return {"lead_id": str(lead.id), "notified": channel is not None, "channel": channel}


async def _get_booking_link(session: AsyncSession, tenant: Tenant, arguments: object) -> dict:
    _validate(NoArgs, "get_booking_link", arguments)
    if not tenant.calendar_url:
        raise ToolError("This business has no booking link. Offer to take contact details instead.")
    return {"booking_url": tenant.calendar_url}


_HANDLERS: dict[str, Callable[[AsyncSession, Tenant, object], Awaitable[dict]]] = {
    "search_tenant_docs": _search_docs,
    "capture_lead": _capture_lead,
    "get_booking_link": _get_booking_link,
}


async def run_tool(session: AsyncSession, tenant: Tenant, name: str, arguments: object) -> dict:
    """Run one tool for one tenant. Raises ToolError if it can't.

    Anything unexpected (a database hiccup, a bug) is logged, the session is rolled
    back so later steps in the same chat still work, and Claude gets a generic
    message instead of a stack trace.
    """
    handler = _HANDLERS.get(name)
    if handler is None:
        raise ToolError(f"Unknown tool: {name}")
    try:
        return await handler(session, tenant, arguments)
    except ToolError:
        raise
    except Exception as exc:
        log.exception("Tool %s failed unexpectedly", name)
        await session.rollback()
        # A rollback makes SQLAlchemy forget every loaded row. The chat route still reads
        # the tenant afterwards (slug, limits), so reload it before carrying on.
        await session.refresh(tenant)
        raise ToolError(f"{name} failed due to an internal error. Carry on without it.") from exc
