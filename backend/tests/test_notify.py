"""Lead alerts: console prints, SES sends (against moto's in-memory fake AWS)."""

from types import SimpleNamespace

import boto3
import pytest
from moto import mock_aws

from app.notify import SUBJECT, ConsoleNotifier, SesNotifier, format_alert

TENANT = SimpleNamespace(business_name="Acme Dental", alert_email="owner@acme.example")
LEAD = SimpleNamespace(
    visitor_name="Sam", visitor_contact="sam@example.com", inquiry_summary="Cleaning", intent="other", urgency="normal"
)


def test_alert_text_has_everything_the_owner_needs() -> None:
    text = format_alert(TENANT, LEAD)
    assert "Acme Dental" in text and "Sam" in text and "sam@example.com" in text and "Cleaning" in text


async def test_console_notifier_prints_to_stdout(capsys) -> None:
    assert await ConsoleNotifier().send_lead_alert(TENANT, LEAD) == "console"
    assert "owner@acme.example" in capsys.readouterr().out


async def test_ses_notifier_sends_through_boto3(monkeypatch) -> None:
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")  # dummy: never real credentials
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    with mock_aws():
        client = boto3.client("sesv2", region_name="us-east-2")
        client.create_email_identity(EmailIdentity="alerts@thewebwiz.us")
        notifier = SesNotifier("alerts@thewebwiz.us", "us-east-2", client=client)
        assert await notifier.send_lead_alert(TENANT, LEAD) == "ses"


def test_ses_requires_a_sender_address() -> None:
    with pytest.raises(RuntimeError, match="SES_FROM_EMAIL"):
        SesNotifier("", "us-east-2")


def test_subject_never_contains_visitor_text() -> None:
    assert "Sam" not in SUBJECT  # fixed string: no header injection from visitor input
