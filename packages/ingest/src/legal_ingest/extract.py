"""Stage 2: per-page extraction, from the text layer or, only without one, OCR.

Each page yields its source glyphs (text-layer characters, or OCR words) with
bounding boxes, and an ``AnchoredText`` whose characters point back at them.
Spaces and line breaks the extractor adds point at the preceding glyph.
"""

import io
import re
import unicodedata
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import pdfplumber
import pypdfium2
from pdfplumber.page import Page
from PIL.Image import Image

from legal_ingest.anchored import AnchoredChar, AnchoredText
from legal_ingest.models import BBox, ExtractionPath
from legal_ingest.ocr import OcrWord

_CID = re.compile(r"\(cid:\d+\)")
MIN_USABLE_CHARS = 10
MAX_UNMAPPED_SHARE = 0.5
SPACE_GAP = 0.25  # of font size: a wider gap between glyphs is a word break


class Ocr(Protocol):
    def words(self, image: Image) -> list[OcrWord]: ...


@dataclass(frozen=True)
class Glyph:
    text: str  # "" for a glyph without a Unicode mapping
    bbox: BBox
    font: str
    confidence: float | None = None  # OCR words only


@dataclass(frozen=True)
class PageExtraction:
    page_number: int
    width: float
    height: float
    path: ExtractionPath
    glyphs: tuple[Glyph, ...]
    text: AnchoredText
    dropped: frozenset[int]
    """Glyphs with no Unicode mapping (``(cid:N)``): they contribute no text."""

    def font_of(self, char: AnchoredChar) -> str:
        return self.glyphs[min(char.origin)].font


def extract(
    pdf: bytes, ocr: Ocr, dpi: int = 300, pages_wanted: Collection[int] | None = None
) -> list[PageExtraction]:
    """Extract every page, or only the 1-based page numbers in ``pages_wanted``."""
    pages: list[PageExtraction] = []
    with pdfplumber.open(io.BytesIO(pdf)) as doc:
        for index, page in enumerate(doc.pages):
            if pages_wanted is not None and index + 1 not in pages_wanted:
                continue
            extraction = _from_text_layer(index + 1, page)
            if extraction is None:
                extraction = _from_ocr(
                    index + 1,
                    pdf=pdf,
                    index=index,
                    width=float(page.width),
                    height=float(page.height),
                    ocr=ocr,
                    dpi=dpi,
                )
            pages.append(extraction)
    return pages


def _from_text_layer(number: int, page: Page) -> PageExtraction | None:
    chars: list[dict[str, Any]] = page.chars
    mapped = sum(1 for c in chars if not _CID.fullmatch(c["text"]) and not c["text"].isspace())
    unmapped = sum(1 for c in chars if _CID.fullmatch(c["text"]))
    if mapped < MIN_USABLE_CHARS or unmapped > MAX_UNMAPPED_SHARE * (mapped + unmapped):
        return None

    glyphs: list[Glyph] = []
    dropped: set[int] = set()
    out: list[AnchoredChar] = []
    line_top = 0.0
    previous: dict[str, Any] = {}

    def emit(text: str, glyph_index: int) -> None:
        out.extend(AnchoredChar(ch, frozenset([glyph_index])) for ch in text)

    for c in chars:
        gi = len(glyphs)
        text = "" if _CID.fullmatch(c["text"]) else unicodedata.normalize("NFC", c["text"])
        bbox = BBox(x0=c["x0"], top=c["top"], x1=c["x1"], bottom=c["bottom"])
        glyphs.append(Glyph(text, bbox, c.get("fontname", "")))
        if not text:
            dropped.add(gi)
            continue
        blank = text.isspace()
        if not out:
            if not blank:
                emit(text, gi)
                line_top, previous = c["top"], c
            continue
        last = max(out[-1].origin)
        if abs(c["top"] - line_top) > 0.5 * c["size"]:
            _trim_trailing_space(out)
            emit("\n", last)
            line_top = c["top"]
        elif blank:
            if out[-1].char not in " \n":
                emit(" ", gi)
        elif out[-1].char not in " \n" and c["x0"] - previous["x1"] > SPACE_GAP * c["size"]:
            emit(" ", last)
        if not blank:
            emit(text, gi)
        previous = c
    _trim_trailing_space(out)
    return PageExtraction(
        number,
        float(page.width),
        float(page.height),
        "text_layer",
        tuple(glyphs),
        AnchoredText(tuple(out)),
        frozenset(dropped),
    )


def _trim_trailing_space(out: list[AnchoredChar]) -> None:
    while out and out[-1].char == " ":
        out.pop()


def _from_ocr(
    number: int, *, pdf: bytes, index: int, width: float, height: float, ocr: Ocr, dpi: int
) -> PageExtraction:
    doc = pypdfium2.PdfDocument(pdf)
    try:
        image = doc[index].render(scale=dpi / 72).to_pil()
    finally:
        doc.close()
    scale = 72 / dpi
    words = ocr.words(image)
    glyphs: list[Glyph] = []
    out: list[AnchoredChar] = []
    current_line: tuple[int, int, int] | None = None
    for word in words:
        gi = len(glyphs)
        text = unicodedata.normalize("NFC", word.text)
        glyphs.append(
            Glyph(
                text,
                BBox(
                    x0=word.left * scale,
                    top=word.top * scale,
                    x1=(word.left + word.width) * scale,
                    bottom=(word.top + word.height) * scale,
                ),
                "ocr",
                word.confidence,
            )
        )
        if out:
            sep = " " if word.line_key == current_line else "\n"
            out.append(AnchoredChar(sep, frozenset([gi - 1])))
        current_line = word.line_key
        out.extend(AnchoredChar(c, frozenset([gi])) for c in text)
    return PageExtraction(
        number, width, height, "ocr", tuple(glyphs), AnchoredText(tuple(out)), frozenset()
    )


def glyph_text(glyphs: Sequence[Glyph], indices: frozenset[int]) -> str:
    return "".join(glyphs[i].text for i in sorted(indices))
