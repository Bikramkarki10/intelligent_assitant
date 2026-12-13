"""Source document acquisition: PDF in, clean anchored text out.

Stages: intake (hash, write-once storage, ``source_document`` row), extraction
(text layer, or OCR only without one), script repair (font maps, lexicon),
numeral normalisation, and output as a ``NormalisedDocument``.
"""

from sqlalchemy import Engine

from legal_ingest.extract import Ocr
from legal_ingest.intake import DuplicateDocumentError, IntakeResult, intake
from legal_ingest.lexicon import Lexicon
from legal_ingest.models import NormalisedDocument
from legal_ingest.pipeline import normalise_pdf
from legal_ingest.storage import ObjectStore


def ingest_pdf(
    pdf: bytes,
    *,
    filename: str,
    source_authority: str,
    engine: Engine,
    store: ObjectStore,
    lexicon: Lexicon,
    ocr: Ocr,
    dpi: int = 300,
) -> NormalisedDocument:
    """Run every stage. Raises ``DuplicateDocumentError`` for a PDF already ingested."""
    registered = intake(
        pdf, filename=filename, source_authority=source_authority, engine=engine, store=store
    )
    pages = normalise_pdf(pdf, lexicon=lexicon, ocr=ocr, dpi=dpi)
    return NormalisedDocument(
        source_document_id=registered.source_document_id, sha256=registered.sha256, pages=pages
    )


__all__ = [
    "DuplicateDocumentError",
    "IntakeResult",
    "Lexicon",
    "NormalisedDocument",
    "ingest_pdf",
    "intake",
    "normalise_pdf",
]
