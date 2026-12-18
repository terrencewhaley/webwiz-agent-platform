"""Tools Claude can use during a chat: save a lead, share the booking link.

Claude never touches the database itself. It asks for a tool by name with JSON
arguments, our code runs it (against this one tenant only), and the result goes
back to Claude. `TOOL_DEFINITIONS` is what we tell Claude exists; `run_tool` is
what actually happens when it asks.
"""

import logging
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Lead, Tenant
from app.notify import get_notifier

log = logging.getLogger(__name__)


class ToolError(Exception):
    """A tool couldn't do its job. The message is shown to Claude, so keep it useful."""


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "capture_lead",
        "description": (
            "Save the visitor's contact details so the business owner can follow up. "
            "Only call this once the visitor has clearly given their name AND a way to "
            "reach them (email or phone) and has agreed to be contacted."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "visitor_name": {"type": "string", "description": "The visitor's name"},
                "visitor_contact": {"type": "string", "description": "Their email or phone number"},
                "inquiry_summary": {
                    "type": "string",
                    "description": "One or two sentences on what they want",
                },
            },
            "required": ["visitor_name", "visitor_contact", "inquiry_summary"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_booking_link",
        "description": "Get the link where the visitor can book an appointment online.",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
]


class CaptureLeadArgs(BaseModel):
    # strip_whitespace runs BEFORE the length checks, so "   " counts as empty.
    visitor_name: str = Field(min_length=1, max_length=255)
    visitor_contact: str = Field(min_length=3, max_length=255)
    inquiry_summary: str = Field(min_length=1, max_length=2000)

    model_config = ConfigDict(str_strip_whitespace=True)

    @field_validator("visitor_contact")
    @classmethod
    def _looks_reachable(cls, value: str) -> str:
        digits = sum(ch.isdigit() for ch in value)
        if "@" not in value and digits < 7:
            raise ValueError("must be an email address or a phone number")
        return value


async def _capture_lead(session: AsyncSession, tenant: Tenant, arguments: dict) -> dict:
    try:
        args = CaptureLeadArgs.model_validate(arguments)
    except ValidationError as exc:
        problems = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
        raise ToolError(f"Invalid lead details ({problems}). Ask the visitor to clarify.") from exc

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


async def _get_booking_link(tenant: Tenant) -> dict:
    if not tenant.calendar_url:
        raise ToolError("This business has no booking link. Offer to take contact details instead.")
    return {"booking_url": tenant.calendar_url}


async def run_tool(session: AsyncSession, tenant: Tenant, name: str, arguments: dict) -> dict:
    """Run one tool for one tenant. Raises ToolError if it can't."""
    if name == "capture_lead":
        return await _capture_lead(session, tenant, arguments)
    if name == "get_booking_link":
        return await _get_booking_link(tenant)
    raise ToolError(f"Unknown tool: {name}")
