"""The citation grammar on the synthetic Acts: format, parse, resolve."""

import dataclasses
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from legal_graph.citation import (
    Ambiguous,
    Context,
    NodeMeta,
    NodeRef,
    Unresolved,
    format,
    parse,
    parse_all,
    squeeze,
)
from legal_graph.citation_index import CitationIndex, load_index
from legal_graph.citation_service import resolve
from legal_graph.corpus import (
    ACT_AMENDED,
    ACT_ENACTED,
    ACT_URN,
    ENGLISH_URN,
    act_versions,
    english_act,
)
from legal_graph.store import persist_instrument, publish_snapshot
from sqlalchemy import Connection, Engine

BEFORE = datetime(2025, 1, 1, tzinfo=UTC)
AFTER = datetime(2025, 9, 1, tzinfo=UTC)


@pytest.fixture(scope="module")
def db(engine: Engine) -> Iterator[Connection]:
    """The two synthetic Acts (one amended), published and rolled back after the module."""
    with engine.connect() as connection:
        transaction = connection.begin()
        enacted, amended = act_versions()
        for graph in (enacted, english_act()):
            persist_instrument(
                connection, graph, source_document_id=None, in_force_from=ACT_ENACTED
            )
        persist_instrument(connection, amended, source_document_id=None, in_force_from=ACT_AMENDED)
        publish_snapshot(connection)
        yield connection
        transaction.rollback()


@pytest.fixture(scope="module")
def index(db: Connection) -> CitationIndex:
    return load_index(db)


def node(index: CitationIndex, urn: str, path: str, at: datetime = AFTER) -> NodeMeta:
    address = index.address_at(urn, path)
    assert address is not None, path
    found = index.version(urn, address, at)
    assert found is not None, path
    return found


def ref(index: CitationIndex, path: str, urn: str = ACT_URN) -> NodeRef:
    return node(index, urn, path).ref


# ---------------------------------------------------------------- format


def test_format_renders_the_three_styles_in_both_languages(index: CitationIndex) -> None:
    clause = node(index, ACT_URN, "ch2.s3.ss2.cl2")
    assert format(clause, "ne", "short") == "दफा ३(२)(ख)"
    assert format(clause, "en", "short") == "s. 3(2)(b)"
    assert format(clause, "ne", "full") == (
        "सार्वजनिक अभिलेख ऐन, २०८१ को दफा ३ को उपदफा (२) को खण्ड (ख)"
    )
    assert format(clause, "en", "full") == (
        "section 3, sub-section (2), clause (b) of Public Records Act, 2081"
    )
    assert format(clause, "ne", "pinpoint") == format(clause, "ne", "full") + ", पृष्ठ १"
    assert format(clause, "en", "pinpoint") == format(clause, "en", "full") + ", p. 1"


def test_format_names_attachments_schedules_and_chapters(index: CitationIndex) -> None:
    assert format(node(index, ACT_URN, "ch2.s3.ss2.cl2.pv1"), "ne", "short") == (
        "दफा ३(२)(ख) को प्रतिबन्धात्मक वाक्यांश"
    )
    assert format(node(index, ACT_URN, "ch2.s3.ex1"), "en", "short") == "s. 3, explanation"
    assert format(node(index, ACT_URN, "sch1"), "ne", "short") == "अनुसूची-१"
    assert format(node(index, ACT_URN, "ch2"), "en", "full") == (
        "chapter 2 of Public Records Act, 2081"
    )


def test_format_has_no_access_to_provision_text() -> None:
    assert "text" not in {f.name for f in dataclasses.fields(NodeMeta)}


# ---------------------------------------------------------------- parse


@pytest.mark.parametrize(
    "citation",
    [
        "दफा ३(२)(ख)",
        "दफा ३ (२) (ख)",
        "दफा३(२)(ख)",
        "धारा ३(२)(ख)",
        "दफा 3(2)(ख)",
        "दफा ३(2)(ख)",
        "section 3(2)(b)",
        "Section 3 (2) (b)",
        "sec. 3(2)(b)",
        "sec.3(2)(b)",
        "s. 3(2)(b)",
        "s.३(२)(b)",
        "s3(2)(b)",
        "दफा ३ को उपदफा (२) को खण्ड (ख)",
        "दफा नं. ३ को उपदफा (२) को खण्ड (ख)",
        "दफा ३ को उप-दफा (२) को खंड (ख)",
        "section 3, sub-section (2), clause (b)",
        "sec. 3, subsec. (2), cl. (b)",
        "clause (b) of sub-section (2) of section 3",
        "cl. (b) of sub-s. (2) of s. 3",
        "सार्वजनिक अभिलेख ऐन, २०८१ को दफा ३ को उपदफा (२) को खण्ड (ख)",
        "सार्वजनिक अभिलेख ऐन,२०८१को दफा३(२)(ख)",
        "सार्वजनिक अभिलेख ऐन, 2081 को दफा ३(२)(ख)",
        "सार्वजनिक अभिलेख ऐन को दफा ३(२)(ख)",
        "section 3(2)(b) of the Public Records Act, 2081",
        "Public Records Act, 2081, s. 3(2)(b), p. 1",
        "यस ऐनको दफा ३(२)(ख)",
    ],
)
def test_every_practitioner_form_parses_to_the_same_clause(
    index: CitationIndex, citation: str
) -> None:
    context = Context(index, instrument=ACT_URN, as_of=AFTER)
    assert parse(citation, context) == ref(index, "ch2.s3.ss2.cl2")


def test_bracketed_kind_comes_from_the_index(index: CitationIndex) -> None:
    context = Context(index, instrument=ACT_URN, as_of=AFTER)
    assert parse("दफा २(क)", context) == ref(index, "ch1.s2.cl1")  # a clause directly under s.2
    assert parse("दफा ३(२)(ख)(१)", context) == ref(index, "ch2.s3.ss2.cl2.sc1")


def test_english_ordinals_resolve_letters_and_roman_numerals(index: CitationIndex) -> None:
    context = Context(index, instrument=ENGLISH_URN, as_of=AFTER)
    assert parse("s. 2(2)(b)(ii)", context) == ref(index, "s2.ss2.cl2.sc2", ENGLISH_URN)
    # roman (ii) and Nepali (२) are one numbering, as in a translation of the Act
    assert parse("दफा २(२)(ख)(२)", context) == ref(index, "s2.ss2.cl2.sc2", ENGLISH_URN)
    # but the letter (i) is not the numeral (i): s. 2(2) has no clause (i)
    assert isinstance(parse("s. 2(2)(i)", context), Unresolved)


def test_relative_citation_resolves_from_the_citing_provision(index: CitationIndex) -> None:
    citing = node(index, ACT_URN, "ch2.s3.ss3")
    context = Context(index, ACT_URN, from_address=citing.address, as_of=AFTER)
    assert parse("उपदफा (२) को खण्ड (ग)", context) == ref(index, "ch2.s3.ss2.cl3")


def test_relative_citation_without_a_citing_provision_is_ambiguous(
    index: CitationIndex,
) -> None:
    result = parse("उपदफा (२)", Context(index, ACT_URN, as_of=AFTER))
    assert isinstance(result, Ambiguous)
    assert ref(index, "ch2.s3.ss2") in result.candidates
    assert ref(index, "ch2.s4.ss2") in result.candidates


def test_unstated_instrument_with_two_matches_is_ambiguous(index: CitationIndex) -> None:
    result = parse("दफा ३", Context(index, as_of=AFTER))
    assert isinstance(result, Ambiguous)
    assert set(result.candidates) == {ref(index, "ch2.s3"), ref(index, "s3", ENGLISH_URN)}


def test_unstated_instrument_with_one_match_resolves(index: CitationIndex) -> None:
    assert parse("दफा ६(२)", Context(index, as_of=AFTER)) == ref(index, "ch2.s6.ss2")


def test_this_act_needs_a_governing_instrument(index: CitationIndex) -> None:
    assert isinstance(parse("यस ऐनको दफा ३", Context(index, as_of=AFTER)), Unresolved)


@pytest.mark.parametrize(
    "citation", ["", "दफा", "सार्वजनिक अभिलेख ऐन, २०८१", "दफा ९९", "hello world", "दफा ३ र ४"]
)
def test_non_citations_and_missing_provisions_are_unresolved(
    index: CitationIndex, citation: str
) -> None:
    assert isinstance(parse(citation, Context(index, ACT_URN, as_of=AFTER)), Unresolved)


def test_lists_and_ranges_give_one_result_each(index: CitationIndex) -> None:
    context = Context(index, ACT_URN, as_of=AFTER)
    assert parse_all("दफा ३ र ४", context) == [ref(index, "ch2.s3"), ref(index, "ch2.s4")]
    assert parse_all("दफा ४ को उपदफा (१) र (२)", context) == [
        ref(index, "ch2.s4.ss1"),
        ref(index, "ch2.s4.ss2"),
    ]
    assert parse_all("दफा ३ देखि ५ सम्म", context) == [
        ref(index, "ch2.s3"),
        ref(index, "ch2.s4"),
        ref(index, "ch2.s5"),
    ]


def test_squeeze_keeps_list_commas_only() -> None:
    assert squeeze("दफा ३, ४") == "दफा3,4"
    assert squeeze("section 3, sub-section (2)") == "section3sub-section(2)"


# ---------------------------------------------------------------- temporal


def test_amended_subsection_resolves_to_the_version_in_force(index: CitationIndex) -> None:
    context = Context(index, ACT_URN)
    before = parse("दफा ४(१)", dataclasses.replace(context, as_of=BEFORE))
    after = parse("दफा ४(१)", dataclasses.replace(context, as_of=AFTER))
    assert before == after  # the same address ...
    assert isinstance(before, NodeRef)
    old = index.version(ACT_URN, before.address, BEFORE)
    new = index.version(ACT_URN, before.address, AFTER)
    assert old is not None
    assert new is not None
    assert old.id != new.id  # ... in force as two different provisions
    assert old.urn.endswith("@2081")
    assert new.urn.endswith("@2082")


def test_added_section_does_not_exist_before_the_amendment(index: CitationIndex) -> None:
    context = Context(index, ACT_URN)
    assert isinstance(parse("दफा ७", dataclasses.replace(context, as_of=BEFORE)), Unresolved)
    assert parse("दफा ७", dataclasses.replace(context, as_of=AFTER)) == ref(index, "ch2.s7")


# ---------------------------------------------------------------- resolve


def test_resolve_returns_node_closure_and_anchor(db: Connection, index: CitationIndex) -> None:
    result = resolve(db, index, "दफा ३(२)(ख)", as_of=AFTER, instrument=ACT_URN)
    assert not isinstance(result, Ambiguous | Unresolved)
    assert result.urn == f"{ACT_URN}#ch2.s3.ss2.cl2@2081"
    assert result.citation["en"]["short"] == "s. 3(2)(b)"
    assert result.anchor.page == 1
    assert result.anchor.boxes
    closure = {k: [n.urn for n in v] for k, v in result.closure.items()}
    assert closure["provisos"] == [f"{ACT_URN}#ch2.s3.ss2.cl2.pv1@2081"]
    assert closure["explanations"] == [f"{ACT_URN}#ch2.s3.ex1@2081"]
    assert closure["penalties"] == [f"{ACT_URN}#ch2.s5@2081"]


def test_resolve_picks_the_version_in_force(db: Connection, index: CitationIndex) -> None:
    old = resolve(db, index, "दफा ४(१)", as_of=BEFORE, instrument=ACT_URN)
    new = resolve(db, index, "दफा ४(१)", as_of=AFTER, instrument=ACT_URN)
    assert not isinstance(old, Ambiguous | Unresolved)
    assert not isinstance(new, Ambiguous | Unresolved)
    assert old.node_id != new.node_id
    assert old.in_force_to == new.in_force_from == ACT_AMENDED
    assert "दश" in (old.text or "")
    assert "पन्ध्र" in (new.text or "")


def test_resolve_never_selects_among_ambiguous_candidates(
    db: Connection, index: CitationIndex
) -> None:
    assert isinstance(resolve(db, index, "दफा ३", as_of=AFTER), Ambiguous)
