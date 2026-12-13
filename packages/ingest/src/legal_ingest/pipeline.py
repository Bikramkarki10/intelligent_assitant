"""Stages 2-5 for one PDF: extraction, script repair, numerals, output."""

from collections.abc import Collection

from legal_ingest.anchored import AnchoredText
from legal_ingest.correct import Corrected, correct
from legal_ingest.detect import PageAssessment, assess
from legal_ingest.extract import Ocr, PageExtraction, extract
from legal_ingest.lexicon import Lexicon
from legal_ingest.models import BBox, NormalisedPage, OffsetBox, Rewrite
from legal_ingest.numerals import normalise_digits
from legal_ingest.repair import Repaired, repair

ANOMALY_PENALTY = 5.0


def normalise_pdf(
    pdf: bytes,
    *,
    lexicon: Lexicon,
    ocr: Ocr,
    dpi: int = 300,
    pages: Collection[int] | None = None,
) -> list[NormalisedPage]:
    """Normalise every page, or only the 1-based page numbers in ``pages``."""
    return [normalise_page(page, lexicon) for page in extract(pdf, ocr, dpi, pages)]


def normalise_page(page: PageExtraction, lexicon: Lexicon) -> NormalisedPage:
    assessment = assess(page, lexicon)
    repaired = repair(page, assessment)
    corrected = correct(
        page,
        repaired.text,
        lexicon,
        suspect=assessment.suspect,
        unmapped=repaired.unmapped,
        legacy=repaired.legacy,
        unsupported=repaired.unsupported,
    )
    surface = corrected.text.text
    return NormalisedPage(
        page_number=page.page_number,
        width=page.width,
        height=page.height,
        extraction_path=page.path,
        encoding_path=_encoding_path(page, assessment),
        text=normalise_digits(surface),
        surface_text=surface,
        offset_boxes=_offset_boxes(page, corrected.text),
        confidence=_confidence(page, assessment, repaired, corrected),
        flagged_spans=corrected.flags,
        rewrites=_rewrites(repaired, corrected),
    )


def _encoding_path(page: PageExtraction, assessment: PageAssessment) -> str:
    if page.path == "ocr":
        return "ocr"
    families = assessment.legacy_families + [
        f"unsupported:{name}" for name in assessment.unsupported_fonts
    ]
    has_unicode = any(
        r.font_map is None and any("ऀ" <= c <= "ॿ" for c in page.text.text[r.start : r.end])
        for r in assessment.runs
    )
    if families:
        path = "+".join(f"legacy:{f}" for f in families)
        return f"{path}+unicode" if has_unicode else path
    return "unicode_suspect" if assessment.suspect else "unicode"


def _offset_boxes(page: PageExtraction, text: AnchoredText) -> list[OffsetBox]:
    boxes: list[OffsetBox] = []
    for i, char in enumerate(text):
        bbox = BBox.union([page.glyphs[g].bbox for g in char.origin])
        if boxes and boxes[-1].bbox == bbox and boxes[-1].end == i:
            boxes[-1] = OffsetBox(start=boxes[-1].start, end=i + 1, bbox=bbox)
        else:
            boxes.append(OffsetBox(start=i, end=i + 1, bbox=bbox))
    return boxes


def _confidence(
    page: PageExtraction, assessment: PageAssessment, repaired: Repaired, corrected: Corrected
) -> float:
    """Base confidence for the path taken, times the share of tokens not flagged."""
    if page.path == "ocr":
        confidences = [g.confidence for g in page.glyphs if g.confidence is not None]
        base = sum(confidences) / len(confidences) if confidences else 0.0
    elif repaired.legacy or repaired.unsupported:
        legacy = len(repaired.legacy) + len(repaired.unsupported)
        base = 1 - (len(repaired.unmapped) + len(repaired.unsupported)) / legacy
    else:
        base = max(0.0, 1 - ANOMALY_PENALTY * assessment.structure.ratio)
    if assessment.suspect and page.path != "ocr":
        base *= 0.5
    flagged = len({(f.start, f.end) for f in corrected.flags})
    unflagged = 1 - flagged / corrected.tokens if corrected.tokens else 1.0
    return round(base * unflagged, 4)


def _rewrites(repaired: Repaired, corrected: Corrected) -> list[Rewrite]:
    """Font-map rewrites moved into final coordinates, plus lexicon corrections."""
    out: list[Rewrite] = []
    for r in repaired.rewrites:
        shift = sum(
            len(c.after) - len(c.before) for c in corrected.corrections if c.old_start < r.start
        )
        same = [c for c in corrected.corrections if r.start <= c.old_start < r.end]
        end = r.end + shift + sum(len(c.after) - len(c.before) for c in same)
        out.append(
            Rewrite(
                start=r.start + shift,
                end=end,
                before=r.before,
                after=r.after,
                rule="font_map",
                detail=r.detail,
            )
        )
    out.extend(
        Rewrite(
            start=c.start,
            end=c.end,
            before=c.before,
            after=c.after,
            rule="lexicon_ed1",
            detail="unique lexicon entry at edit distance 1",
        )
        for c in corrected.corrections
    )
    return sorted(out, key=lambda r: (r.start, r.rule))
