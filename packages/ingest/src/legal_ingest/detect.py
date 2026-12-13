"""Stage 3a: decide how each run of a page is encoded.

Two kinds of evidence:

* **font-map signatures**: the run's font name matches a known legacy font
  (Preeti, Kantipur, ...); or, when the font name says nothing, the run's
  text converted with a font map yields known words (lexicon plus the map's
  common words) at a high rate;
* **statistics** on the Unicode Devanagari text: the share of invalid conjunct
  sequences, ZWJ/ZWNJ in impossible positions, and orphaned matras. A high
  score marks the page ``unicode_suspect``: nothing is rewritten on that basis
  alone, but unverifiable tokens are flagged.
"""

import re
from dataclasses import dataclass
from typing import Literal

from legal_ingest.anchored import AnchoredText
from legal_ingest.devanagari import StructureReport, analyse, is_devanagari
from legal_ingest.extract import PageExtraction
from legal_ingest.fontmaps import FONT_MAPS, FontMap, font_map_for, unsupported_legacy_font
from legal_ingest.lexicon import Lexicon

SUSPECT_ANOMALY_RATIO = 0.02
STATISTICAL_MIN_TOKENS = 5
STATISTICAL_MIN_HIT_RATE = 0.3
_ASCII_TOKEN = re.compile(r"\S+")


@dataclass(frozen=True)
class Run:
    start: int
    end: int
    font: str
    font_map: FontMap | None
    signature: Literal["font_name", "statistical"] | None
    unsupported: str | None = None
    """A known legacy font with no map: its text is unreadable and gets flagged."""


@dataclass(frozen=True)
class PageAssessment:
    runs: tuple[Run, ...]
    structure: StructureReport
    """Statistics over the page's Unicode (non-legacy) Devanagari text."""

    @property
    def legacy_families(self) -> list[str]:
        return sorted({r.font_map.family for r in self.runs if r.font_map is not None})

    @property
    def unsupported_fonts(self) -> list[str]:
        return sorted({r.unsupported for r in self.runs if r.unsupported})

    @property
    def suspect(self) -> bool:
        return self.structure.ratio > SUSPECT_ANOMALY_RATIO


def assess(page: PageExtraction, lexicon: Lexicon) -> PageAssessment:
    if page.path == "ocr":
        runs: tuple[Run, ...] = (Run(0, len(page.text), "ocr", None, None),)
        return PageAssessment(runs, analyse(page.text.text))

    spans = _font_spans(page)
    by_font: dict[str, list[tuple[int, int]]] = {}
    for start, end, font in spans:
        by_font.setdefault(font, []).append((start, end))
    decisions = {
        font: _decide(font, page.text, ranges, lexicon) for font, ranges in by_font.items()
    }
    runs = tuple(
        Run(start, end, font, *decisions[font], unsupported=unsupported_legacy_font(font))
        for start, end, font in spans
    )
    unicode_text = "".join(
        page.text.text[r.start : r.end] for r in runs if r.font_map is None and not r.unsupported
    )
    return PageAssessment(runs, analyse(unicode_text))


def _font_spans(page: PageExtraction) -> list[tuple[int, int, str]]:
    """Maximal runs of one font; whitespace joins the run before it."""
    spans: list[tuple[int, int, str]] = []
    for i, char in enumerate(page.text):
        font = page.font_of(char)
        if spans and (char.char.isspace() or spans[-1][2] == font):
            spans[-1] = (spans[-1][0], i + 1, spans[-1][2])
        else:
            spans.append((i, i + 1, font))
    return spans


def _decide(
    font: str, text: AnchoredText, ranges: list[tuple[int, int]], lexicon: Lexicon
) -> tuple[FontMap | None, Literal["font_name", "statistical"] | None]:
    by_name = font_map_for(font)
    if by_name is not None:
        return by_name, "font_name"
    raw = " ".join(text.text[s:e] for s, e in ranges)
    if any(is_devanagari(c) for c in raw):
        return None, None
    tokens = _ASCII_TOKEN.findall(raw)
    if len(tokens) < STATISTICAL_MIN_TOKENS:
        return None, None
    for font_map in FONT_MAPS.values():
        known = lexicon.words | font_map.common_words
        converted = font_map.convert(
            AnchoredText.build((c, frozenset([0])) for c in " ".join(tokens))
        ).text.text.split()
        if sum(t in known for t in converted) / len(converted) >= STATISTICAL_MIN_HIT_RATE:
            return font_map, "statistical"
    return None, None
