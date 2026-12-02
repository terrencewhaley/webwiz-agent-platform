"""Raw-document storage behind a Strategy interface.

STORAGE_BACKEND=local -> files under LOCAL_STORAGE_DIR (dev parity, zero cost)
STORAGE_BACKEND=s3    -> boto3 S3 in AWS_REGION (us-east-2)

Keys are always built by the app (`tenants/{slug}/{source_id}.pdf`), never
from user-supplied filenames, so path traversal is impossible by construction;
LocalStorage still double-checks that resolved paths stay inside its root.

boto3 is synchronous, so S3 calls run via `asyncio.to_thread` to keep the event
loop free. In production boto3 finds credentials from the ECS IAM Task Role
automatically — no keys in code or env.
"""

import asyncio
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import Protocol

import boto3

from app.config import REPO_ROOT, get_settings


class StorageBackend(Protocol):
    async def save(self, key: str, data: bytes, content_type: str) -> None: ...
    async def delete(self, key: str) -> None: ...


class LocalStorage:
    def __init__(self, root: str) -> None:
        # Relative paths are anchored at the repo root, not the process cwd.
        path = Path(root)
        self.root = (path if path.is_absolute() else REPO_ROOT / path).resolve()

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError(f"Storage key escapes storage root: {key!r}")
        return path

    async def save(self, key: str, data: bytes, content_type: str) -> None:
        path = self._path(key)

        def _write() -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

        await asyncio.to_thread(_write)

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self._path(key).unlink, missing_ok=True)


class S3Storage:
    def __init__(self, bucket: str, region: str, client=None) -> None:
        self.bucket = bucket
        # One client per process: boto3 clients are thread-safe and creating
        # them is relatively expensive.
        self.client = client or boto3.client("s3", region_name=region)

    async def save(self, key: str, data: bytes, content_type: str) -> None:
        # upload_fileobj switches to multipart automatically for large files.
        # Encryption at rest (SSE-S3) is applied by default on all new buckets.
        await asyncio.to_thread(
            self.client.upload_fileobj,
            BytesIO(data),
            self.bucket,
            key,
            ExtraArgs={"ContentType": content_type},
        )

    async def delete(self, key: str) -> None:
        # DeleteObject is idempotent: deleting a missing key is not an error.
        await asyncio.to_thread(self.client.delete_object, Bucket=self.bucket, Key=key)


@lru_cache
def get_storage() -> StorageBackend:
    settings = get_settings()
    if settings.storage_backend == "s3":
        return S3Storage(settings.s3_bucket, settings.aws_region)
    return LocalStorage(settings.local_storage_dir)
