"""Stage 3c: lexicon-backed correction and flagging.

A token is rewritten only when its raw form is not in the lexicon and exactly
one lexicon entry is at edit distance 1. Anything that looks wrong but cannot
be verified that way is flagged and left exactly as it was.

Correction also needs evidence that the token is corrupt: a structural
anomaly, an OCR word below the confidence floor, or a ``unicode_suspect``
page. Absence from the lexicon alone is not evidence. Nepali inflections are
routinely one edit apart (गर्न / गर्ने / गर्नु), and a wordlist seeded from
definitions sections cannot list them all: applying the edit-distance rule to
every out-of-lexicon token rewrote 27 correct words on the Preeti fixture.
Well-formed text from a clean Unicode layer or a font-map conversion is
trusted as extracted (the font map is itself the verification).
"""

import re
from dataclasses import dataclass
from difflib import SequenceMatcher

from legal_ingest.anchored import AnchoredChar, AnchoredText
from legal_ingest.devanagari import analyse, is_devanagari
from legal_ingest.extract import PageExtraction
from legal_ingest.lexicon import Lexicon
from legal_ingest.models import FlaggedSpan, FlagReason

TOKEN = re.compile(r"[^\s।॥,;:()\[\]“”\"'‘’–—\-.?!]+")
OCR_CONFIDENCE_FLOOR = 0.90


@dataclass(frozen=True)
class Correction:
    start: int
    end: int
    before: str
    after: str
    old_start: int
    """Start of the token before any correction on this page (repair coordinates)."""


@dataclass(frozen=True)
class Corrected:
    text: AnchoredText
    corrections: list[Correction]
    flags: list[FlaggedSpan]
    tokens: int


def correct(
    page: PageExtraction,
    text: AnchoredText,
    lexicon: Lexicon,
    *,
    suspect: bool,
    unmapped: set[int],
    legacy: set[int],
    unsupported: set[int] | None = None,
) -> Corrected:
    chars = list(text.chars)
    corrections: list[Correction] = []
    flags: list[FlaggedSpan] = []
    shift = 0
    matches = list(TOKEN.finditer(text.text))
    for match in matches:
        start, end = match.start() + shift, match.end() + shift
        token = match.group()
        old_start = match.start()

        def flag(
            reason: FlagReason,
            candidates: list[str] | None = None,
            span: tuple[int, int, str] = (start, end, token),
        ) -> None:
            flags.append(
                FlaggedSpan(
                    start=span[0],
                    end=span[1],
                    text=span[2],
                    reason=reason,
                    candidates=candidates or [],
                )
            )

        if unsupported and any(i in unsupported for i in range(old_start, match.end())):
            flag("unsupported_legacy_font")
            continue
        if any(i in unmapped for i in range(old_start, match.end())):
            flag("unmapped_legacy_glyph")
            continue
        origins = text.origin_of(old_start, match.end())
        if page.dropped and any(min(origins) < d < max(origins) for d in page.dropped):
            flag("dropped_glyph")
            continue
        if any(c.isdigit() for c in token):
            # Numbers cannot be checked against a wordlist. From OCR, a low
            # confidence is the only signal available, so it is flagged.
            if page.path == "ocr" and _ocr_confidence(page, origins) < OCR_CONFIDENCE_FLOOR:
                flag("low_ocr_confidence")
            continue
        if not any(is_devanagari(c) for c in token):
            continue
        if token in lexicon:
            continue
        anomalous = bool(analyse(token).anomalies)
        from_map = any(i in legacy for i in range(old_start, match.end()))
        low_confidence = (
            page.path == "ocr" and _ocr_confidence(page, origins) < OCR_CONFIDENCE_FLOOR
        )
        if not (anomalous or low_confidence or (suspect and not from_map)):
            continue
        candidates = lexicon.edit_distance_one(token)
        if len(candidates) == 1:
            replacement = _align(chars[start:end], candidates[0])
            chars[start:end] = replacement
            corrections.append(
                Correction(start, start + len(replacement), token, candidates[0], old_start)
            )
            shift += len(replacement) - len(token)
            continue
        if len(candidates) > 1:
            flag("ambiguous_lexicon_match", candidates)
        elif anomalous:
            flag("structural_anomaly")
        elif low_confidence:
            flag("low_ocr_confidence")
        else:
            flag("unverified_token")
    return Corrected(AnchoredText(tuple(chars)), corrections, flags, len(matches))


def _ocr_confidence(page: PageExtraction, origins: frozenset[int]) -> float:
    return min(page.glyphs[g].confidence or 0.0 for g in origins)


def _align(old: list[AnchoredChar], new: str) -> list[AnchoredChar]:
    """New characters keep the origin of the old character they replace or sit next to."""
    out: list[AnchoredChar] = []
    old_text = "".join(c.char for c in old)
    for op, i1, i2, j1, j2 in SequenceMatcher(None, old_text, new, autojunk=False).get_opcodes():
        if op == "equal":
            out.extend(old[i1:i2])
        elif op in ("replace", "insert"):
            source = old[i1:i2] or old[max(i1 - 1, 0) : max(i1, 1)]
            origin = frozenset().union(*(c.origin for c in source))
            out.extend(AnchoredChar(c, origin) for c in new[j1:j2])
    return out
