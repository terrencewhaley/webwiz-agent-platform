"""Tell the business owner about a new lead, behind a Strategy interface.

NOTIFY_BACKEND=console -> print the alert to stdout (local dev, zero setup)
NOTIFY_BACKEND=ses     -> email via Amazon SES (boto3), in AWS_REGION (us-east-2)

In production boto3 finds credentials from the ECS IAM Task Role, so no AWS keys
live in code or env. Two SES facts to handle in Milestone 5: the sender address
(SES_FROM_EMAIL) must be a verified identity, and a new SES account starts in the
"sandbox", where recipients must be verified too until you request production access.
"""

import asyncio
from functools import lru_cache
from typing import Protocol

import boto3

from app.config import get_settings
from app.models import Lead, Tenant

# Fixed subject: visitor-supplied text never goes into an email header.
SUBJECT = "New lead from your website chat"
SUBJECT_URGENT = "URGENT: new lead from your website chat"  # picked from a fixed list, never from visitor text


def subject_for(lead: Lead) -> str:
    return SUBJECT_URGENT if lead.urgency == "urgent" else SUBJECT


def format_alert(tenant: Tenant, lead: Lead) -> str:
    return (
        f"A visitor to {tenant.business_name}'s website chat asked to be contacted.\n\n"
        f"Name: {lead.visitor_name}\n"
        f"Contact: {lead.visitor_contact}\n"
        f"About: {lead.inquiry_summary or '(none given)'}\n"
        f"Wants: {lead.intent}\n"
        f"Urgency: {lead.urgency}\n"
    )


class Notifier(Protocol):
    async def send_lead_alert(self, tenant: Tenant, lead: Lead) -> str:
        """Send the alert. Returns the channel used ("console" or "ses")."""
        ...


class ConsoleNotifier:
    async def send_lead_alert(self, tenant: Tenant, lead: Lead) -> str:
        print(f"\n--- LEAD ALERT to {tenant.alert_email} ---\n{format_alert(tenant, lead)}", flush=True)
        return "console"


class SesNotifier:
    def __init__(self, from_email: str, region: str, client=None) -> None:
        if not from_email:
            raise RuntimeError("NOTIFY_BACKEND=ses requires SES_FROM_EMAIL")
        self.from_email = from_email
        # One shared client: boto3 clients are thread-safe and costly to create.
        self.client = client or boto3.client("sesv2", region_name=region)

    async def send_lead_alert(self, tenant: Tenant, lead: Lead) -> str:
        # boto3 is synchronous, so run it off the event loop.
        await asyncio.to_thread(
            self.client.send_email,
            FromEmailAddress=self.from_email,
            Destination={"ToAddresses": [tenant.alert_email]},
            Content={
                "Simple": {
                    "Subject": {"Data": subject_for(lead), "Charset": "UTF-8"},
                    "Body": {"Text": {"Data": format_alert(tenant, lead), "Charset": "UTF-8"}},
                }
            },
        )
        return "ses"


@lru_cache
def get_notifier() -> Notifier:
    settings = get_settings()
    if settings.notify_backend == "ses":
        return SesNotifier(settings.ses_from_email, settings.aws_region)
    return ConsoleNotifier()
