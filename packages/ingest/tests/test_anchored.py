import unicodedata

from hypothesis import given
from hypothesis import strategies as st
from legal_ingest.anchored import AnchoredText, nfc, replace

DEVANAGARI = st.text(
    alphabet=st.characters(min_codepoint=0x0900, max_codepoint=0x097F), max_size=30
)


def anchored(text: str) -> AnchoredText:
    return AnchoredText.build((c, frozenset([i])) for i, c in enumerate(text))


@given(DEVANAGARI)
def test_nfc_keeps_every_character_anchored(text: str) -> None:
    out = nfc(anchored(text))
    assert out.text == unicodedata.normalize("NFC", text)
    assert all(c.origin and c.origin <= set(range(len(text))) for c in out)
    assert set().union(*(c.origin for c in out)) == set(range(len(text)))


@given(text=st.text(min_size=1, max_size=20), new=st.text(max_size=10), data=st.data())
def test_replace_inherits_the_span_origin(text: str, new: str, data: st.DataObject) -> None:
    start = data.draw(st.integers(0, len(text) - 1))
    end = data.draw(st.integers(start + 1, len(text)))
    out = replace(anchored(text), start, end, new)
    assert out.text == text[:start] + new + text[end:]
    assert all(
        c.origin == frozenset(range(start, end)) for c in out.chars[start : start + len(new)]
    )
