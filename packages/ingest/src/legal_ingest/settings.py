"""Ingest configuration, from ``INGEST_*`` environment variables."""

from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class IngestSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="INGEST_")

    minio_endpoint: str = "localhost:9000"
    minio_access_key: str = "minioadmin"
    minio_secret_key: str = "minioadmin"  # noqa: S105 - local development default
    minio_secure: bool = False
    bucket: str = "legal-source-documents"
    retention_mode: Literal["GOVERNANCE", "COMPLIANCE"] = "GOVERNANCE"
    retention_days: int = 3650

    tesseract_cmd: str = "tesseract"
    tessdata_dir: Path | None = None
    ocr_language: str = "nep"
    ocr_dpi: int = 300
