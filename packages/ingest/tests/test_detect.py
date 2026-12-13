from legal_ingest.anchored import AnchoredChar, AnchoredText
from legal_ingest.detect import assess
from legal_ingest.devanagari import analyse
from legal_ingest.extract import Glyph, PageExtraction
from legal_ingest.lexicon import Lexicon
from legal_ingest.models import BBox

BOX = BBox(x0=0, top=0, x1=1, bottom=1)


def page_in_font(text: str, font: str) -> PageExtraction:
    glyphs = tuple(Glyph(c, BOX, font) for c in text)
    chars = tuple(AnchoredChar(c, frozenset([i])) for i, c in enumerate(text))
    return PageExtraction(1, 600, 800, "text_layer", glyphs, AnchoredText(chars), frozenset())


def test_well_formed_unicode_has_no_anomalies() -> None:
    report = analyse("नेपाल सरकारको राष्ट्रिय कार्यकारी समिति भगवान् क्षतिपूर्ति")
    assert report.anomalies == ()


def test_anomaly_kinds() -> None:
    report = analyse("ाक क्ा क‍ख")
    assert report.count("orphaned_matra") == 1
    assert report.count("invalid_conjunct") == 1
    assert report.count("zw_impossible") == 1


def test_legacy_font_detected_by_name() -> None:
    run = assess(page_in_font("sf] ;/sf/", "ABCDEF+Preeti"), Lexicon([])).runs[0]
    assert run.font_map is not None
    assert run.signature == "font_name"


def test_legacy_encoding_detected_statistically_when_font_name_is_unknown() -> None:
    text = "g]kfn ;/sf/sf] o; P]g sf] bkmf adf]lhd ug]{ 5"
    run = assess(page_in_font(text, "F12"), Lexicon([])).runs[0]
    assert run.font_map is not None
    assert run.signature == "statistical"


def test_english_text_is_not_mistaken_for_preeti() -> None:
    text = "The Act shall come into force on the date of its publication in the Gazette"
    run = assess(page_in_font(text, "Times-Roman"), Lexicon([])).runs[0]
    assert run.font_map is None
