"""Lexicon correction and flagging: nothing unverifiable is ever rewritten."""

from legal_ingest.anchored import AnchoredChar, AnchoredText
from legal_ingest.correct import Corrected, correct
from legal_ingest.detect import assess
from legal_ingest.extract import Glyph, PageExtraction
from legal_ingest.lexicon import Lexicon
from legal_ingest.models import BBox
from legal_ingest.pipeline import normalise_page

LEXICON = Lexicon(["राष्ट्रिय", "कार्यकारी", "समिति", "नेपाल", "गर्ने", "गर्नु"])
BOX = BBox(x0=10, top=10, x1=20, bottom=20)


def unicode_page(
    text: str, path: str = "text_layer", confidence: float | None = None
) -> PageExtraction:
    glyphs = tuple(Glyph(c, BOX, "NotoSansDevanagari", confidence) for c in text)
    chars = tuple(AnchoredChar(c, frozenset([i])) for i, c in enumerate(text))
    return PageExtraction(1, 600, 800, path, glyphs, AnchoredText(chars), frozenset())  # type: ignore[arg-type]


def run(page: PageExtraction, *, suspect: bool = False) -> Corrected:
    return correct(page, page.text, LEXICON, suspect=suspect, unmapped=set(), legacy=set())


def test_well_formed_clean_unicode_word_is_trusted_even_if_near_a_lexicon_word() -> None:
    result = run(unicode_page("गर्न"))  # ED1 from both गर्ने and गर्नु, but valid as it is
    assert result.text.text == "गर्न"
    assert result.corrections == []
    assert result.flags == []


def test_damaged_token_with_a_unique_candidate_is_corrected() -> None:
    result = run(unicode_page("कार्यकारीी"))  # doubled matra: structurally impossible
    assert result.text.text == "कार्यकारी"
    assert [(c.before, c.after) for c in result.corrections] == [("कार्यकारीी", "कार्यकारी")]


def test_damaged_token_with_two_candidates_is_flagged_not_guessed() -> None:
    result = run(unicode_page("गर्नेु"))  # one edit from both गर्ने and गर्नु
    assert result.text.text == "गर्नेु"
    assert result.corrections == []
    assert [(f.reason, f.candidates) for f in result.flags] == [
        ("ambiguous_lexicon_match", ["गर्नु", "गर्ने"])
    ]


def test_damaged_token_without_candidate_is_flagged_and_left_alone() -> None:
    result = run(unicode_page("ािक"))
    assert result.text.text == "ािक"
    assert [f.reason for f in result.flags] == ["structural_anomaly"]


def test_glyph_order_garbage_on_a_suspect_page_is_flagged_never_rewritten() -> None:
    """The kind of output legacy-font PDFs give, quoted in the milestone brief.

    No font map matches, and the tokens are not within edit distance 1 of a
    lexicon entry, so they must be flagged and left exactly as extracted.
    """
    text = "राजष्‍ट रय कायकन ारी"
    page = unicode_page(text)
    result = run(page, suspect=True)
    assert result.text.text == text
    assert result.corrections == []
    assert {f.text for f in result.flags} >= {"राजष्‍ट", "रय", "कायकन", "ारी"}


def test_suspect_statistics_on_glyph_order_garbage() -> None:
    page = unicode_page("ि कतब ारी ाे ‍क " * 5)
    assessment = assess(page, LEXICON)
    assert assessment.suspect
    out = normalise_page(page, LEXICON)
    assert out.encoding_path == "unicode_suspect"
    assert out.confidence < 0.5
    assert out.rewrites == []


def test_low_confidence_ocr_word_is_corrected_only_with_a_unique_candidate() -> None:
    corrected = run(unicode_page("समितो", path="ocr", confidence=0.5))
    assert corrected.text.text == "समिति"
    flagged = run(unicode_page("परिक्षण", path="ocr", confidence=0.5))
    assert flagged.text.text == "परिक्षण"
    assert [f.reason for f in flagged.flags] == ["low_ocr_confidence"]


def test_confident_ocr_word_is_trusted() -> None:
    result = run(unicode_page("समितो", path="ocr", confidence=0.97))
    assert result.text.text == "समितो"
    assert result.corrections == []
