"""S3-compatible object storage (SeaweedFS locally/on-prem, any S3 service in production).

Design
------
* Photos go **directly from the phone to storage** with short-lived pre-signed URLs; image bytes
  never pass through the API process (keeps API replicas light and fast).
* The API generates every object key; clients can't choose where they write.
* A pre-signed PUT signs the ``Content-Type`` and ``Content-Length`` the client declared, so the
  storage rejects a different type or size (the API has already capped the size).
* With ``s3_same_origin`` the URLs are returned as same-origin paths that the gateway proxies to
  the storage endpoint (no CORS, CSP stays ``connect-src 'self'``, storage isn't exposed directly).
* boto3 is synchronous: network calls run in a worker thread; pre-signing is pure computation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING
from urllib.parse import urlsplit, urlunsplit

import boto3
from anyio import to_thread
from botocore.config import Config
from botocore.exceptions import ClientError

from app.core.config import Settings

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client


@dataclass(frozen=True, slots=True)
class StoredObject:
    key: str
    size_bytes: int
    content_type: str | None


class ObjectTooLargeError(Exception):
    """The object exceeds the size the caller is willing to read."""


class Storage:
    def __init__(self, settings: Settings) -> None:
        self.bucket = settings.s3_bucket
        self._same_origin = settings.s3_same_origin
        self._upload_ttl = settings.upload_url_ttl_seconds
        self._download_ttl = settings.download_url_ttl_seconds
        self._client: S3Client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint_url,
            region_name=settings.s3_region,
            aws_access_key_id=settings.s3_access_key_id.get_secret_value(),
            aws_secret_access_key=settings.s3_secret_access_key.get_secret_value(),
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},  # /<bucket>/<key>: one host, proxy-friendly
                retries={"max_attempts": 3, "mode": "standard"},
                connect_timeout=3,
                read_timeout=15,
            ),
        )

    # ---------------------------------------------------------------- pre-signed URLs

    def _public(self, url: str) -> str:
        """Same-origin mode: keep only path + query; the gateway forwards it to storage."""
        if not self._same_origin:
            return url
        parts = urlsplit(url)
        return urlunsplit(("", "", parts.path, parts.query, ""))

    def presign_put(self, key: str, content_type: str, size_bytes: int) -> str:
        url = self._client.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": self.bucket,
                "Key": key,
                "ContentType": content_type,
                "ContentLength": size_bytes,
            },
            ExpiresIn=self._upload_ttl,
            HttpMethod="PUT",
        )
        return self._public(url)

    def presign_get(self, key: str, *, download_name: str | None = None) -> str:
        params: dict[str, str] = {"Bucket": self.bucket, "Key": key}
        if download_name:
            params["ResponseContentDisposition"] = f'inline; filename="{download_name}"'
        url = self._client.generate_presigned_url(
            "get_object", Params=params, ExpiresIn=self._download_ttl, HttpMethod="GET"
        )
        return self._public(url)

    @property
    def upload_ttl_seconds(self) -> int:
        return self._upload_ttl

    # ---------------------------------------------------------------- object access

    async def head(self, key: str) -> StoredObject | None:
        def _head() -> StoredObject | None:
            try:
                meta = self._client.head_object(Bucket=self.bucket, Key=key)
            except ClientError as exc:
                if exc.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
                    return None
                raise
            return StoredObject(key, int(meta["ContentLength"]), meta.get("ContentType"))

        return await to_thread.run_sync(_head)

    async def read(self, key: str, max_bytes: int) -> bytes:
        def _read() -> bytes:
            body = self._client.get_object(Bucket=self.bucket, Key=key)["Body"]
            try:
                data = body.read(max_bytes + 1)
            finally:
                body.close()
            if len(data) > max_bytes:
                raise ObjectTooLargeError(key)
            return data

        return await to_thread.run_sync(_read)

    async def delete(self, key: str) -> None:
        await to_thread.run_sync(lambda: self._client.delete_object(Bucket=self.bucket, Key=key))

    async def ensure_bucket(self) -> bool:
        """Create the bucket if it doesn't exist (setup/CLI only). Returns True if created."""

        def _ensure() -> bool:
            try:
                self._client.head_bucket(Bucket=self.bucket)
                return False
            except ClientError:
                self._client.create_bucket(Bucket=self.bucket)
                return True

        return await to_thread.run_sync(_ensure)

    async def ping(self) -> bool:
        def _ping() -> bool:
            try:
                self._client.head_bucket(Bucket=self.bucket)
                return True
            except Exception:
                return False

        return await to_thread.run_sync(_ping)


_clients: dict[int, Storage] = {}


def get_storage(settings: Settings) -> Storage:
    """One client per settings object (boto3 clients are thread-safe and reuse connections)."""
    storage = _clients.get(id(settings))
    if storage is None:
        storage = _clients[id(settings)] = Storage(settings)
    return storage
