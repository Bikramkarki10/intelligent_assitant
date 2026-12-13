"""Devanagari ordinals parse to their face value and sort in alphabet order."""

import random

from hypothesis import given
from hypothesis import strategies as st
from legal_graph.ordinals import CONSONANTS, VOWELS, Ordinal, parse_ordinal


def ordinal(raw: str) -> Ordinal:
    parsed = parse_ordinal(raw)
    assert parsed is not None, raw
    return parsed


def test_consonants_count_from_one() -> None:
    assert [ordinal(c).value for c in "कखग"] == [1, 2, 3]
    assert ordinal("ञ").value == 10
    assert ordinal("ह").value == 33
    assert [ordinal(c).value for c in ("क्ष", "त्र", "ज्ञ")] == [34, 35, 36]


def test_digits_in_either_script() -> None:
    assert ordinal("३२").value == ordinal("32").value == 32
    assert ordinal("१०").series == "number"


def test_vowel_series() -> None:
    assert [ordinal(v).value for v in VOWELS] == list(range(1, 11))
    assert ordinal("आ").series == "vowel"


def test_inserted_ordinals_sort_between_neighbours() -> None:
    raws = ["७", "६ख", "६", "६क", "५"]
    assert sorted(raws, key=lambda r: ordinal(r).sort_key) == ["५", "६", "६क", "६ख", "७"]
    clauses = ["ख", "क१", "क", "क२"]
    assert sorted(clauses, key=lambda r: ordinal(r).sort_key) == ["क", "क१", "क२", "ख"]
    assert ordinal("६क").value == 6
    assert ordinal("६क").suffix == 1


def test_clause_letters_sort_in_alphabet_order_not_code_point_order() -> None:
    # In Unicode order ज्ञ (ज + ् + ञ) sorts right after ज, and क्ष before ख;
    # in the alphabet they come last.
    shuffled = CONSONANTS.copy()
    random.Random(7).shuffle(shuffled)  # noqa: S311 - a fixed test shuffle
    assert sorted(shuffled) != CONSONANTS
    assert sorted(shuffled, key=lambda r: ordinal(r).sort_key) == CONSONANTS


def test_ten_sorts_after_nine() -> None:
    raws = ["१०", "९", "११", "१", "२"]
    assert sorted(raws) != ["१", "२", "९", "१०", "११"]  # string order is wrong
    assert sorted(raws, key=lambda r: ordinal(r).sort_key) == ["१", "२", "९", "१०", "११"]


@given(st.lists(st.sampled_from(CONSONANTS), min_size=1, max_size=40))
def test_sorting_by_key_is_sorting_by_alphabet_position(letters: list[str]) -> None:
    by_key = sorted(letters, key=lambda r: ordinal(r).sort_key)
    assert by_key == sorted(letters, key=CONSONANTS.index)


@given(st.lists(st.integers(min_value=1, max_value=999), min_size=1, max_size=30))
def test_devanagari_numbers_sort_numerically(values: list[int]) -> None:
    deva = ["".join("०१२३४५६७८९"[int(d)] for d in str(v)) for v in values]
    assert [ordinal(r).value for r in sorted(deva, key=lambda r: ordinal(r).sort_key)] == sorted(
        values
    )


def test_latin_and_roman() -> None:
    assert ordinal("c").value == 3
    assert ordinal("iv").series == "roman"
    assert ordinal("iv").value == 4
    assert ordinal("i").series == "latin"  # ambiguous: the parser tries both readings


def test_not_ordinals() -> None:
    for raw in ("", "क ख", "१.६५", "abc", "कको"):
        assert parse_ordinal(raw) is None, raw
