"""Output of the ingest pipeline."""

import bisect
import uuid
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, model_validator

ExtractionPath = Literal["text_layer", "ocr"]
FlagReason = Literal[
    "unmapped_legacy_glyph",
    "unsupported_legacy_font",
    "structural_anomaly",
    "ambiguous_lexicon_match",
    "unverified_token",
    "low_ocr_confidence",
    "dropped_glyph",
]


class BBox(BaseModel):
    """PDF user-space box in points, top-left origin (pdfplumber convention)."""

    model_config = ConfigDict(frozen=True)

    x0: float
    top: float
    x1: float
    bottom: float

    @classmethod
    def union(cls, boxes: "list[BBox]") -> "BBox":
        return cls(
            x0=min(b.x0 for b in boxes),
            top=min(b.top for b in boxes),
            x1=max(b.x1 for b in boxes),
            bottom=max(b.bottom for b in boxes),
        )


class OffsetBox(BaseModel):
    """Characters ``[start, end)`` of the page text lie in ``bbox``."""

    model_config = ConfigDict(frozen=True)

    start: int
    end: int
    bbox: BBox


class FlaggedSpan(BaseModel):
    """A span repair could not verify. It was left as extracted, never rewritten."""

    start: int
    end: int
    text: str
    reason: FlagReason
    candidates: list[str] = []


class Rewrite(BaseModel):
    """A span whose text differs from what was extracted, and the rule that justifies it."""

    start: int
    end: int
    before: str
    after: str
    rule: Literal["font_map", "lexicon_ed1"]
    detail: str


class NormalisedPage(BaseModel):
    page_number: int  # 1-based
    width: float
    height: float
    extraction_path: ExtractionPath
    encoding_path: str
    """``unicode``, ``unicode_suspect``, ``legacy:<family>`` (``+unicode`` if mixed), ``ocr``."""
    text: str
    """Repaired text with every Devanagari digit mapped to ASCII."""
    surface_text: str
    """Repaired text with numerals as printed. Same length as ``text``: offsets are shared."""
    offset_boxes: list[OffsetBox]
    """Contiguous, ordered cover of ``[0, len(text))``."""
    confidence: float
    flagged_spans: list[FlaggedSpan]
    rewrites: list[Rewrite]

    @model_validator(mode="after")
    def _offsets_cover_text(self) -> Self:
        if len(self.text) != len(self.surface_text):
            raise ValueError("text and surface_text must have equal length")
        position = 0
        for box in self.offset_boxes:
            if box.start != position or box.end <= box.start:
                raise ValueError(f"offset_boxes not contiguous at {position}")
            position = box.end
        if position != len(self.text):
            raise ValueError(f"offset_boxes cover {position} of {len(self.text)} chars")
        return self

    def bbox_at(self, offset: int) -> BBox:
        if not 0 <= offset < len(self.text):
            raise IndexError(offset)
        starts = [b.start for b in self.offset_boxes]
        return self.offset_boxes[bisect.bisect_right(starts, offset) - 1].bbox

    def bbox_of(self, start: int, end: int) -> BBox:
        return BBox.union([self.bbox_at(i) for i in range(start, end)])


class NormalisedDocument(BaseModel):
    source_document_id: uuid.UUID | None
    sha256: str
    pages: list[NormalisedPage]
