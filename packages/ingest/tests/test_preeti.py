"""Preeti font map, checked against Preeti text as it appears in real documents."""

import pytest
from hypothesis import given
from hypothesis import strategies as st
from legal_ingest.anchored import AnchoredText
from legal_ingest.fontmaps import font_map_for
from legal_ingest.fontmaps.preeti import PREETI

REAL_WORLD = {
    "g]kfn /fi6« a}+s": "नेपाल राष्ट्र बैंक",
    "sf]": "को",
    "ug]{": "गर्ने",
    "ljlw": "विधि",
    "P]g": "ऐन",
    "cfof]u": "आयोग",
    "bkmf": "दफा",
    "pkbkmf": "उपदफा",
    ";/sf/": "सरकार",
    "sfo{sf/L": "कार्यकारी",
    "/fli6«o": "राष्ट्रिय",
    "dGqfno": "मन्त्रालय",
    "lhNnf": "जिल्ला",
    "cbfnt": "अदालत",
    "k|b]z": "प्रदेश",
    "/x]sf]": "रहेको",
    "x'g]": "हुने",
    "lgb]{zg": "निर्देशन",
    "sfof{no": "कार्यालय",
    "sf/0f": "कारण",
    "sd{rf/L": "कर्मचारी",
    "ljifo": "विषय",
    "!@#": "१२३",
}


def anchored(raw: str) -> AnchoredText:
    return AnchoredText.build((c, frozenset([i])) for i, c in enumerate(raw))


@pytest.mark.parametrize(("raw", "unicode"), REAL_WORLD.items())
def test_real_world_preeti_strings(raw: str, unicode: str) -> None:
    conversion = PREETI.convert(anchored(raw))
    assert conversion.text.text == unicode
    assert conversion.unmapped == ()


@pytest.mark.parametrize("fontname", ["ABCDEF+Preeti", "Preeti-Bold", "KANTIPUR", "XYZ+Kantipur"])
def test_font_name_signatures(fontname: str) -> None:
    font_map = font_map_for(fontname)
    assert font_map is not None
    assert font_map.family == "preeti"


@pytest.mark.parametrize("fontname", ["NotoSansDevanagari", "Times-Roman", "Mangal"])
def test_other_fonts_have_no_map(fontname: str) -> None:
    assert font_map_for(fontname) is None


def test_unknown_glyph_is_kept_and_reported() -> None:
    conversion = PREETI.convert(anchored("ld×"))
    assert conversion.text.text == "मि×"
    assert [conversion.text[i].char for i in conversion.unmapped] == ["×"]


@given(
    st.text(alphabet=st.sampled_from(sorted(set("".join(PREETI.glyphs)) | {" ", "×"})), max_size=40)
)
def test_every_output_char_points_at_input_glyphs(raw: str) -> None:
    conversion = PREETI.convert(anchored(raw))
    used: set[int] = set()
    for char in conversion.text:
        assert char.origin
        assert char.origin <= set(range(len(raw)))
        used |= char.origin
    assert used >= {i for i, c in enumerate(raw) if not c.isspace()}  # no glyph is dropped
