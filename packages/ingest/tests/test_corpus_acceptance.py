"""Acceptance criteria, measured on the fixture corpus (tests/fixtures).

Pages with a text layer (clean Unicode, legacy Preeti, mixed numerals) must
reach 99% token agreement with gold. Scanned pages are measured and reported
separately with their own floor, as agreed for this milestone.
"""

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any

import pytest
from legal_evals.text_metrics import token_agreement
from legal_ingest.correct import correct
from legal_ingest.detect import assess
from legal_ingest.extract import glyph_text
from legal_ingest.lexicon import Lexicon, levenshtein_is_one
from legal_ingest.models import BBox, NormalisedPage
from legal_ingest.repair import repair

IngestedDoc = Any  # the conftest dataclass: gold, extractions, pages

TEXT_LAYER_TARGET = 0.99
SCANNED_FLOOR = 0.97  # measured 0.9889 locally (Tesseract 5.4); CI runs 5.3
WORD = re.compile(r"\S+")


def agreement(docs: list[IngestedDoc]) -> float:
    errors = total = 0
    for doc in docs:
        for page, gold in zip(doc.pages, doc.gold.pages, strict=True):
            e, t = token_agreement(page.surface_text, gold["text"])
            errors, total = errors + e, total + t
    return 1 - errors / total


def test_fixture_set_covers_every_category_in_at_least_20_pages(
    corpus: dict[str, IngestedDoc],
) -> None:
    assert sum(len(d.pages) for d in corpus.values()) >= 20
    assert {d.gold.category for d in corpus.values()} == {
        "clean_unicode",
        "legacy_font",
        "scanned",
        "mixed_numerals",
    }


def test_extraction_and_encoding_paths_are_recorded(corpus: dict[str, IngestedDoc]) -> None:
    expected = {
        "clean_unicode": ("text_layer", "unicode"),
        "legacy_font": ("text_layer", "legacy:preeti"),
        "scanned": ("ocr", "ocr"),
        "mixed_numerals": ("text_layer", "unicode"),
    }
    for doc in corpus.values():
        for page in doc.pages:
            assert (page.extraction_path, page.encoding_path) == expected[doc.gold.category], (
                doc.gold.name,
                page.page_number,
            )


def test_text_layer_pages_reach_99_percent_token_agreement(
    corpus: dict[str, IngestedDoc],
) -> None:
    text_layer = [d for d in corpus.values() if d.gold.category != "scanned"]
    for doc in text_layer:
        print(f"{doc.gold.name}: {agreement([doc]):.4f}")
    overall = agreement(text_layer)
    print(f"text-layer pages overall: {overall:.4f}")
    assert overall >= TEXT_LAYER_TARGET


@pytest.mark.parametrize("category", ["clean_unicode", "legacy_font", "mixed_numerals"])
def test_each_text_layer_category_reaches_99_percent(
    corpus: dict[str, IngestedDoc], category: str
) -> None:
    assert (
        agreement([d for d in corpus.values() if d.gold.category == category]) >= TEXT_LAYER_TARGET
    )


def test_scanned_pages_agreement_reported_separately(corpus: dict[str, IngestedDoc]) -> None:
    scanned = agreement([d for d in corpus.values() if d.gold.category == "scanned"])
    print(f"scanned (OCR) pages: {scanned:.4f}")
    assert scanned >= SCANNED_FLOOR


# ------------------------------------------------- offsets back to the page


def _inside(box: BBox, page: NormalisedPage) -> bool:
    return 0 <= box.x0 <= box.x1 <= page.width and 0 <= box.top <= box.bottom <= page.height


def test_every_character_offset_resolves_to_a_box_on_its_page(
    corpus: dict[str, IngestedDoc],
) -> None:
    checked = 0
    for doc in corpus.values():
        for page in doc.pages:
            for offset in range(len(page.text)):
                box = page.bbox_at(offset)
                assert _inside(box, page), (doc.gold.name, page.page_number, offset, box)
                checked += 1
    assert checked > 5000


def _overlaps(a: BBox, b: list[float]) -> bool:
    x0, top, x1, bottom = b
    return a.x0 < x1 and x0 < a.x1 and a.top < bottom and top < a.bottom


def test_repaired_words_map_back_to_where_they_were_drawn(
    corpus: dict[str, IngestedDoc],
) -> None:
    """Each repaired word's box overlaps the box the gold word was drawn in.

    Text-layer pages: the full box. Scanned pages: OCR boxes are image
    measurements, so only the line (vertical band) is compared.
    """
    matched = 0
    for doc in corpus.values():
        for page, gold in zip(doc.pages, doc.gold.pages, strict=True):
            found = [(m.group(), m.start(), m.end()) for m in WORD.finditer(page.surface_text)]
            gold_words = gold["words"]
            norm = [unicodedata.normalize("NFC", w["text"]) for w in gold_words]
            ops = SequenceMatcher(None, norm, [w for w, _, _ in found], autojunk=False)
            for block in ops.get_matching_blocks():
                for k in range(block.size):
                    gold_word = gold_words[block.a + k]
                    _, start, end = found[block.b + k]
                    box = page.bbox_of(start, end)
                    target = gold_word["bbox"]
                    if doc.gold.category == "scanned":
                        target = [box.x0, target[1], box.x1, target[3]]
                    assert _overlaps(box, target), (doc.gold.name, page.page_number, gold_word, box)
                    matched += 1
    assert matched > 1000


# ------------------------------------------------------------ numerals


def test_mixed_numeral_references_normalise_correctly(corpus: dict[str, IngestedDoc]) -> None:
    doc = corpus["notice_mixed_numerals"]
    surface = "\n".join(p.surface_text for p in doc.pages)
    normalised = "\n".join(p.text for p in doc.pages)
    references = doc.gold.data["references"]
    assert len(references) >= 20
    for ref in references:
        start = surface.find(ref["surface"])
        assert start >= 0, f"reference {ref['surface']!r} not found in repaired text"
        assert normalised[start : start + len(ref["surface"])] == ref["normalised"]


# ------------------------------------------------- rewrites are justified


def test_no_token_is_rewritten_without_a_font_map_or_lexicon_match(
    corpus: dict[str, IngestedDoc], lexicon: Lexicon
) -> None:
    """Compare every output word with the text of the source glyphs it came from.

    The glyphs come from each character's recorded origin, not from the
    pipeline's list of rewrites, so this checks that list. Any word that differs
    from its source glyphs must be covered by a font-map rewrite or a lexicon
    rewrite at edit distance 1. OCR glyphs are whole words, so an OCR token
    counts as unchanged if it is part of its source word.
    """
    differing = 0
    for doc in corpus.values():
        for page, source in zip(doc.pages, doc.extractions, strict=True):
            assessment = assess(source, lexicon)
            repaired = repair(source, assessment)
            final = correct(
                source,
                repaired.text,
                lexicon,
                suspect=assessment.suspect,
                unmapped=repaired.unmapped,
                legacy=repaired.legacy,
            ).text
            assert final.text == page.surface_text
            for match in WORD.finditer(final.text):
                start, end = match.span()
                raw = unicodedata.normalize(
                    "NFC", glyph_text(source.glyphs, final.origin_of(start, end))
                )
                word = match.group()
                if raw == word or (source.path == "ocr" and word in raw):
                    continue
                differing += 1
                covering = [r for r in page.rewrites if r.start < end and start < r.end]
                assert covering, (doc.gold.name, page.page_number, raw, word)
                for rewrite in covering:
                    assert rewrite.rule in ("font_map", "lexicon_ed1")
                    if rewrite.rule == "lexicon_ed1":
                        assert levenshtein_is_one(rewrite.before, rewrite.after)
                        assert rewrite.before not in lexicon
                        assert rewrite.after in lexicon
                    else:
                        assert source.path == "text_layer"
    assert differing > 100  # the Preeti document is rewritten throughout


def test_ocr_tokens_are_rewritten_only_by_lexicon_matches(corpus: dict[str, IngestedDoc]) -> None:
    for page in corpus["act_c_scanned"].pages:
        assert {r.rule for r in page.rewrites} <= {"lexicon_ed1"}


# ------------------------------------------- unverifiable tokens are flagged


def test_unmapped_legacy_glyph_is_flagged_not_rewritten(corpus: dict[str, IngestedDoc]) -> None:
    page = corpus["act_b_preeti"].pages[1]
    flagged = [f for f in page.flagged_spans if f.reason == "unmapped_legacy_glyph"]
    assert [f.text for f in flagged] == ["मि×"]
    span = flagged[0]
    assert page.surface_text[span.start : span.end] == "मि×"  # left exactly as converted


def test_lexicon_corrects_a_token_with_evidence_of_damage(corpus: dict[str, IngestedDoc]) -> None:
    rewrites = [
        r for p in corpus["act_b_preeti"].pages for r in p.rewrites if r.rule == "lexicon_ed1"
    ]
    assert [(r.before, r.after) for r in rewrites] == [("कार्यकारीी", "कार्यकारी")]


def test_flagged_pages_lose_confidence(corpus: dict[str, IngestedDoc]) -> None:
    pages = corpus["act_b_preeti"].pages
    assert pages[1].confidence < 1.0
    assert all(p.confidence == 1.0 for p in corpus["act_a_clean"].pages)
