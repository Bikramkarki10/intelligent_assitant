"""Stage 1: hash, store write-once, and register a source document."""

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

import pypdfium2
from legal_graph.models import SourceDocument
from sqlalchemy import Engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from legal_ingest.storage import ObjectStore


class IntakeError(ValueError):
    pass


class DuplicateDocumentError(IntakeError):
    def __init__(self, sha256: str, existing_id: uuid.UUID, original_filename: str | None) -> None:
        self.sha256 = sha256
        self.existing_id = existing_id
        super().__init__(
            f"Duplicate document: SHA-256 {sha256} was already ingested as "
            f"source_document {existing_id}"
            + (f" (original filename {original_filename!r})" if original_filename else "")
            + ". Nothing was stored."
        )


@dataclass(frozen=True)
class IntakeResult:
    source_document_id: uuid.UUID
    sha256: str
    storage_uri: str
    page_count: int


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def intake(
    pdf: bytes,
    *,
    filename: str,
    source_authority: str,
    engine: Engine,
    store: ObjectStore,
) -> IntakeResult:
    if not pdf.startswith(b"%PDF-"):
        raise IntakeError(f"{filename} is not a PDF")
    digest = sha256_hex(pdf)
    with Session(engine) as session:
        existing = session.scalars(
            select(SourceDocument).where(SourceDocument.sha256 == digest)
        ).one_or_none()
        if existing is not None:
            raise DuplicateDocumentError(digest, existing.id, existing.original_filename)

    try:
        document = pypdfium2.PdfDocument(pdf)
    except pypdfium2.PdfiumError as exc:
        raise IntakeError(f"{filename} could not be opened as a PDF: {exc}") from exc
    try:
        page_count = len(document)
    finally:
        document.close()
    # Upload first: the key is the hash, so a retry after a failed insert reuses
    # the locked object instead of orphaning a second copy.
    uri = store.put_locked(f"sha256/{digest}.pdf", pdf, "application/pdf")
    try:
        with Session(engine) as session, session.begin():
            row = SourceDocument(
                sha256=digest,
                storage_uri=uri,
                source_authority=source_authority,
                retrieved_at=datetime.now(UTC),
                page_count=page_count,
                original_filename=filename,
            )
            session.add(row)
            session.flush()
            row_id = row.id
    except IntegrityError as exc:  # a concurrent intake of the same bytes won the race
        with Session(engine) as session:
            winner = session.scalars(
                select(SourceDocument).where(SourceDocument.sha256 == digest)
            ).one()
            raise DuplicateDocumentError(digest, winner.id, winner.original_filename) from exc
    return IntakeResult(row_id, digest, uri, page_count)
