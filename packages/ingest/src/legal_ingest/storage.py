"""Write-once object storage for source PDFs (MinIO with object lock)."""

import io
from datetime import UTC, datetime, timedelta
from typing import Protocol

from minio import Minio
from minio.commonconfig import COMPLIANCE, GOVERNANCE
from minio.error import S3Error
from minio.retention import Retention

from legal_ingest.settings import IngestSettings


class ObjectStore(Protocol):
    def put_locked(self, key: str, data: bytes, content_type: str) -> str:
        """Store ``data`` under ``key`` with retention; return its URI. Idempotent per key."""
        ...


class MinioObjectStore:
    def __init__(self, settings: IngestSettings, client: Minio | None = None) -> None:
        self._settings = settings
        self._client = client or Minio(
            settings.minio_endpoint,
            access_key=settings.minio_access_key,
            secret_key=settings.minio_secret_key,
            secure=settings.minio_secure,
        )
        self.bucket = settings.bucket

    @property
    def client(self) -> Minio:
        return self._client

    def ensure_bucket(self) -> None:
        """Create the bucket with object lock enabled. Lock cannot be added later."""
        if not self._client.bucket_exists(self.bucket):
            self._client.make_bucket(self.bucket, object_lock=True)
        if self._client.get_object_lock_config(self.bucket) is None:
            raise RuntimeError(f"bucket {self.bucket} exists without object lock")

    def put_locked(self, key: str, data: bytes, content_type: str) -> str:
        uri = f"s3://{self.bucket}/{key}"
        try:
            self._client.stat_object(self.bucket, key)
            return uri  # content-addressed: same key, same bytes, already locked
        except S3Error as exc:
            if exc.code not in ("NoSuchKey", "NoSuchObject"):
                raise
        mode = GOVERNANCE if self._settings.retention_mode == "GOVERNANCE" else COMPLIANCE
        until = datetime.now(UTC) + timedelta(days=self._settings.retention_days)
        self._client.put_object(
            self.bucket,
            key,
            io.BytesIO(data),
            length=len(data),
            content_type=content_type,
            retention=Retention(mode, until),
        )
        return uri
