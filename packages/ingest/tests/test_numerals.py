import pytest
from hypothesis import given
from hypothesis import strategies as st
from legal_ingest.numerals import normalise_digits


@pytest.mark.parametrize(
    ("surface", "normalised"),
    [
        ("दफा 1२", "दफा 12"),
        ("दफा ७ को उपदफा (3)", "दफा 7 को उपदफा (3)"),
        ("नियम १०2 को उपनियम (३)", "नियम 102 को उपनियम (3)"),
        ("मिति 2081।0४।1५", "मिति 2081।04।15"),
        ("दफा 21क", "दफा 21क"),
        ("अनुसूची-१", "अनुसूची-1"),
        ("०१२३४५६७८९", "0123456789"),
        ("दफा", "दफा"),
    ],
)
def test_mixed_script_references(surface: str, normalised: str) -> None:
    assert normalise_digits(surface) == normalised


@given(st.text())
def test_character_wise_and_length_preserving(text: str) -> None:
    out = normalise_digits(text)
    assert len(out) == len(text)
    for before, after in zip(text, out, strict=True):
        if before in "०१२३४५६७८९":
            assert after == str("०१२३४५६७८९".index(before))
        else:
            assert after == before
