from dataclasses import dataclass
from pathlib import Path

import pytest
from legal_evals.corpus import GoldDocument, load_corpus
from legal_ingest.extract import PageExtraction, extract
from legal_ingest.lexicon import Lexicon
from legal_ingest.models import NormalisedPage
from legal_ingest.ocr import TesseractOcr
from legal_ingest.pipeline import normalise_page, normalise_pdf
from legal_ingest.settings import IngestSettings

FIXTURES = Path(__file__).resolve().parent / "fixtures"
SEED_ACT = "act_a_clean"


@dataclass(frozen=True)
class IngestedDoc:
    gold: GoldDocument
    extractions: list[PageExtraction]
    pages: list[NormalisedPage]


@pytest.fixture(scope="session")
def ocr() -> TesseractOcr:
    return TesseractOcr(IngestSettings())


@pytest.fixture(scope="session")
def lexicon(ocr: TesseractOcr) -> Lexicon:
    """Seeded the way production seeds it: from the definitions section of an ingested act."""
    pdf = (FIXTURES / "pdf" / f"{SEED_ACT}.pdf").read_bytes()
    pages = normalise_pdf(pdf, lexicon=Lexicon([]), ocr=ocr)
    return Lexicon.from_definitions(["\n".join(p.surface_text for p in pages)])


@pytest.fixture(scope="session")
def corpus(ocr: TesseractOcr, lexicon: Lexicon) -> dict[str, IngestedDoc]:
    docs = {}
    for gold in load_corpus(FIXTURES):
        extractions = extract(gold.pdf, ocr)
        pages = [normalise_page(e, lexicon) for e in extractions]
        docs[gold.name] = IngestedDoc(gold, extractions, pages)
    return docs
