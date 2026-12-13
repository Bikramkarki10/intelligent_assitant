"""Stage 1 against real services: MinIO with object lock, and Postgres."""

import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from legal_graph.models import SourceDocument
from legal_ingest import ingest_pdf
from legal_ingest.intake import DuplicateDocumentError, IntakeError, intake, sha256_hex
from legal_ingest.lexicon import Lexicon
from legal_ingest.ocr import TesseractOcr
from legal_ingest.settings import IngestSettings
from legal_ingest.storage import MinioObjectStore
from minio.commonconfig import GOVERNANCE
from minio.error import S3Error
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture(scope="module")
def store() -> MinioObjectStore:
    settings = IngestSettings(bucket="legal-test-source-documents", retention_days=1)
    minio_store = MinioObjectStore(settings)
    minio_store.ensure_bucket()
    return minio_store


def unique_pdf(name: str = "notice_mixed_numerals") -> bytes:
    """A real fixture PDF made unique by a trailing comment, so each test gets a new hash."""
    pdf = (FIXTURES / "pdf" / f"{name}.pdf").read_bytes()
    return pdf + f"\n% test {uuid.uuid4()}\n".encode()


def rows_with(engine: Engine, digest: str) -> int:
    with Session(engine) as session:
        return (
            session.scalar(
                select(func.count())
                .select_from(SourceDocument)
                .where(SourceDocument.sha256 == digest)
            )
            or 0
        )


def test_intake_registers_and_stores_write_once(engine: Engine, store: MinioObjectStore) -> None:
    pdf = unique_pdf()
    result = intake(pdf, filename="notice.pdf", source_authority="test", engine=engine, store=store)

    assert result.sha256 == sha256_hex(pdf)
    assert result.page_count == 3
    assert result.storage_uri == f"s3://{store.bucket}/sha256/{result.sha256}.pdf"
    with Session(engine) as session:
        row = session.get_one(SourceDocument, result.source_document_id)
        assert (row.sha256, row.storage_uri, row.page_count, row.original_filename) == (
            result.sha256,
            result.storage_uri,
            3,
            "notice.pdf",
        )
        assert row.source_authority == "test"
        assert row.retrieved_at is not None

    key = f"sha256/{result.sha256}.pdf"
    stat = store.client.stat_object(store.bucket, key)
    retention = store.client.get_object_retention(store.bucket, key, version_id=stat.version_id)
    assert retention is not None
    assert retention.mode == GOVERNANCE
    assert retention.retain_until_date > datetime.now(UTC)
    with pytest.raises(S3Error) as exc:  # the stored version cannot be deleted
        store.client.remove_object(store.bucket, key, version_id=stat.version_id)
    assert "WORM protected" in (exc.value.message or "")  # MinIO's refusal (code InvalidRequest)
    assert store.client.get_object(store.bucket, key).read() == pdf


def test_bucket_has_object_lock_enabled(store: MinioObjectStore) -> None:
    assert store.client.get_object_lock_config(store.bucket) is not None


def test_duplicate_is_rejected_with_a_clear_message(
    engine: Engine, store: MinioObjectStore
) -> None:
    pdf = unique_pdf()
    first = intake(pdf, filename="first.pdf", source_authority="test", engine=engine, store=store)
    with pytest.raises(DuplicateDocumentError) as exc:
        intake(pdf, filename="second.pdf", source_authority="test", engine=engine, store=store)

    message = str(exc.value)
    assert message.startswith("Duplicate document: SHA-256 ")
    assert first.sha256 in message
    assert str(first.source_document_id) in message
    assert "'first.pdf'" in message
    assert exc.value.existing_id == first.source_document_id
    assert rows_with(engine, first.sha256) == 1


def test_non_pdf_is_rejected(engine: Engine, store: MinioObjectStore) -> None:
    with pytest.raises(IntakeError, match="not a PDF"):
        intake(b"hello", filename="x.txt", source_authority="test", engine=engine, store=store)


def test_corrupt_pdf_is_rejected(engine: Engine, store: MinioObjectStore) -> None:
    with pytest.raises(IntakeError, match="could not be opened"):
        intake(
            b"%PDF-1.7 garbage",
            filename="bad.pdf",
            source_authority="test",
            engine=engine,
            store=store,
        )


def test_ingest_pdf_runs_every_stage(engine: Engine, store: MinioObjectStore) -> None:
    pdf = unique_pdf()
    doc = ingest_pdf(
        pdf,
        filename="notice.pdf",
        source_authority="test",
        engine=engine,
        store=store,
        lexicon=Lexicon([]),
        ocr=TesseractOcr(IngestSettings()),
    )
    assert doc.source_document_id is not None
    assert doc.sha256 == sha256_hex(pdf)
    assert [p.page_number for p in doc.pages] == [1, 2, 3]
    assert "दफा 12" in doc.pages[0].text
    assert "दफा 1२" in doc.pages[0].surface_text
    with pytest.raises(DuplicateDocumentError):
        ingest_pdf(
            pdf,
            filename="again.pdf",
            source_authority="test",
            engine=engine,
            store=store,
            lexicon=Lexicon([]),
            ocr=TesseractOcr(IngestSettings()),
        )
