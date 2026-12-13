from hypothesis import given
from hypothesis import strategies as st
from legal_ingest.lexicon import Lexicon, definitions_sections, levenshtein_is_one


def levenshtein(a: str, b: str) -> int:
    previous = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        current = [i]
        for j, y in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (x != y)))
        previous = current
    return previous[-1]


SMALL = st.text(alphabet="कखगमनरािीुे्", max_size=6)


@given(words=st.lists(SMALL, max_size=30), query=SMALL)
def test_edit_distance_one_matches_brute_force(words: list[str], query: str) -> None:
    lexicon = Lexicon(words)
    expected = sorted(w for w in lexicon.words if levenshtein(query, w) == 1)
    assert lexicon.edit_distance_one(query) == expected


@given(a=SMALL, b=SMALL)
def test_levenshtein_is_one(a: str, b: str) -> None:
    assert levenshtein_is_one(a, b) == (levenshtein(a, b) == 1)


ACT = """१. संक्षिप्त नाम: यस ऐनको नाम परीक्षण ऐन रहेको छ ।
२. परिभाषा: विषय वा प्रसङ्गले अर्को अर्थ नलागेमा यस ऐनमा,–
(क) “अदालत” भन्नाले जिल्ला अदालत सम्झनु पर्छ ।
(ख) “समिति” भन्नाले न्यायिक समिति सम्झनु पर्छ ।
३. उजुरी: कुनै व्यक्तिले उजुरी दिन सक्नेछ ।
"""


def test_seeded_from_definitions_section_only() -> None:
    assert len(definitions_sections(ACT)) == 1
    lexicon = Lexicon.from_definitions([ACT])
    assert {"अदालत", "समिति", "न्यायिक", "भन्नाले", "जिल्ला"} <= lexicon.words
    assert "उजुरी" not in lexicon  # section ३, after the definitions
    assert "संक्षिप्त" not in lexicon  # section १, before them
