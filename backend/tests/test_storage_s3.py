"""S3Storage against moto's in-memory fake S3: no real AWS calls, no cost."""

import boto3
import pytest
from moto import mock_aws

from app.storage import S3Storage

REGION = "us-east-2"
BUCKET = "webwiz-agent-sources-test"


@pytest.fixture
def s3_client(monkeypatch):
    # Dummy creds so boto3 never looks for (or uses) real ones.
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    with mock_aws():
        client = boto3.client("s3", region_name=REGION)
        client.create_bucket(
            Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": REGION}
        )
        yield client


async def test_s3_save_and_delete(s3_client) -> None:
    storage = S3Storage(BUCKET, REGION, client=s3_client)
    key = "tenants/acme/123.pdf"

    await storage.save(key, b"%PDF-1.4 data", "application/pdf")
    obj = s3_client.get_object(Bucket=BUCKET, Key=key)
    with obj["Body"] as body:
        assert body.read() == b"%PDF-1.4 data"
    assert obj["ContentType"] == "application/pdf"

    await storage.delete(key)
    assert s3_client.list_objects_v2(Bucket=BUCKET).get("KeyCount") == 0
    await storage.delete(key)  # idempotent: deleting again is fine
