"""Stage 3b: apply detected font maps run by run; NFC each run so offsets stay exact."""

import re
import unicodedata
from dataclasses import dataclass, field

from legal_ingest.anchored import AnchoredText, nfc
from legal_ingest.detect import PageAssessment
from legal_ingest.extract import PageExtraction, glyph_text

_TOKEN = re.compile(r"\S+")


@dataclass(frozen=True)
class MapRewrite:
    start: int
    end: int
    before: str
    after: str
    detail: str


@dataclass
class Repaired:
    text: AnchoredText
    rewrites: list[MapRewrite] = field(default_factory=list)
    unmapped: set[int] = field(default_factory=set)
    legacy: set[int] = field(default_factory=set)
    """Offsets of characters produced by a font map."""
    unsupported: set[int] = field(default_factory=set)
    """Offsets of characters in a legacy font that has no map."""


def repair(page: PageExtraction, assessment: PageAssessment) -> Repaired:
    result = Repaired(AnchoredText())
    for run in assessment.runs:
        piece = page.text.slice(run.start, run.end)
        offset = len(result.text)
        if run.font_map is None:
            if run.unsupported:
                result.unsupported.update(range(offset, offset + len(piece)))
            result.text = result.text + nfc(piece)
            continue
        converted = run.font_map.convert(piece)
        result.text = result.text + converted.text
        result.unmapped.update(offset + i for i in converted.unmapped)
        result.legacy.update(range(offset, offset + len(converted.text)))
        detail = f"{run.font_map.family} via {run.signature}"
        for match in _TOKEN.finditer(converted.text.text):
            start, end = match.span()
            before = glyph_text(page.glyphs, converted.text.origin_of(start, end))
            if unicodedata.normalize("NFC", before) != match.group():
                result.rewrites.append(
                    MapRewrite(offset + start, offset + end, before, match.group(), detail)
                )
    return result
