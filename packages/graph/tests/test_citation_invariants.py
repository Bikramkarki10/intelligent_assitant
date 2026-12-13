"""Citation invariants over the whole corpus: every node, every style, both languages.

Run with ``pytest -m invariant``. The corpus is every NRB directive plus the
synthetic Acts (one of them amended); see ``legal_graph.corpus``.
"""

import random
from collections import defaultdict
from collections.abc import Iterator
from datetime import datetime

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from legal_graph.build import InstrumentGraph
from legal_graph.citation import (
    ALIASES,
    ATTACHMENTS,
    DIVISIONS,
    LANGS,
    STYLES,
    Ambiguous,
    Context,
    Lang,
    MetaStep,
    NodeMeta,
    NodeRef,
    Unresolved,
    format,
    parse,
    parse_all,
    readings,
    series_class,
)
from legal_graph.citation_index import CitationIndex, load_index
from legal_graph.citation_service import resolve
from legal_graph.corpus import ACT_AMENDED, ACT_URN, publish_citation_corpus
from legal_graph.ordinals import DEVANAGARI_DIGITS, parse_ordinal
from sqlalchemy import Connection, Engine, text

pytestmark = pytest.mark.invariant


@pytest.fixture(scope="module")
def db(engine: Engine, nrb_directives: list[InstrumentGraph]) -> Iterator[Connection]:
    with engine.connect() as connection:
        transaction = connection.begin()
        publish_citation_corpus(connection, nrb_directives)
        yield connection
        transaction.rollback()


@pytest.fixture(scope="module")
def index(db: Connection) -> CitationIndex:
    return load_index(db)


def context_for(node: NodeMeta, index: CitationIndex, *, named: bool) -> Context:
    """The short style names no instrument: it is read under the node's own."""
    return Context(index, None if named else node.instrument.urn, as_of=node.valid_from)


# ---------------------------------------------------------------- 1. round trip


def test_round_trip_holds_for_every_node_style_and_language(index: CitationIndex) -> None:
    nodes = index.nodes()
    assert len(nodes) > 1000  # every NRB directive and both Act versions
    failures = []
    checked = 0
    for node in nodes:
        for style in STYLES:
            for lang in LANGS:
                citation = format(node, lang, style)
                result = parse(citation, context_for(node, index, named=style != "short"))
                checked += 1
                if result != node.ref:
                    failures.append((node.urn, style, lang, citation, result))
    assert checked == len(nodes) * len(STYLES) * len(LANGS)
    assert failures == []


def _digits(text: str, rng: random.Random) -> str:
    """Each digit independently in Devanagari or Arabic numerals."""
    out = []
    for ch in text:
        if ch.isdigit() and rng.random() < 0.5:
            value = int(ch) if ch.isascii() else DEVANAGARI_DIGITS.index(ch)
            out.append(DEVANAGARI_DIGITS[value] if ch.isascii() else str(value))
        else:
            out.append(ch)
    return "".join(out)


def _spacing(text: str, rng: random.Random) -> str:
    """Spaces dropped or doubled at random: citations are written both ways."""
    return "".join(
        "" if ch == " " and rng.random() < 0.5 else ch * (1 + (ch == " " and rng.random() < 0.2))
        for ch in text
    )


def practitioner_form(node: NodeMeta, rng: random.Random) -> str:
    """A citation of ``node`` as a practitioner might write it: any alias for
    each level, a script per ordinal, "of" chains in either direction."""
    parts = []
    for step in node.steps:
        word = rng.choice(ALIASES[step.kind])
        if step.kind in ATTACHMENTS:
            parts.append(word + (f" ({step.value})" if step.value > 1 else ""))
            continue
        ordinal = parse_ordinal(step.raw) if step.raw else None
        raw = rng.choice([step.raw, ordinal.latin()]) if ordinal else step.raw
        if not raw:
            parts.append(word)
        elif step.kind in ("section", *DIVISIONS):
            parts.append(f"{word} {raw}")
        else:
            parts.append(f"{word} ({raw})")
    if rng.random() < 0.5:
        joined = " को ".join(parts) if rng.random() < 0.5 else ", ".join(parts)
    else:
        joined = " of ".join(reversed(parts))
    return _spacing(_digits(joined, rng), rng)


def _node(index: CitationIndex, pick: int) -> NodeMeta:
    nodes = sorted(index.nodes(), key=lambda m: m.urn)
    return nodes[pick % len(nodes)]


PICKS = st.integers(min_value=0, max_value=10**6)
SEEDS = st.integers(min_value=0, max_value=2**32)


@settings(max_examples=1500, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(pick=PICKS, seed=SEEDS)
def test_round_trip_survives_aliases_numerals_and_spacing(
    index: CitationIndex, pick: int, seed: int
) -> None:
    node = _node(index, pick)
    rng = random.Random(seed)  # noqa: S311 - variety, not secrecy
    citation = practitioner_form(node, rng)
    assert parse(citation, context_for(node, index, named=False)) == node.ref, citation


# ---------------------------------------------------------------- 2. self-reference


def test_every_extracted_reference_resolves_under_its_own_instrument(
    db: Connection, index: CitationIndex, nrb_directives: list[InstrumentGraph]
) -> None:
    """Each reference M3 extracted, parsed under its own instrument from the
    citing provision, names the provisions M3 linked it to and nothing else.

    A reference M3 could not link (its target is not in the directive: a
    schedule printed in the compilation's annex, a point the directive does
    not have) is recorded as a graph exception; it must stay ``Unresolved``,
    never be guessed into a match.
    """
    linked = _cross_instrument_links(db)
    outcomes: dict[str, int] = defaultdict(int)
    failures = []
    for graph in nrb_directives:
        urn = graph.meta.urn
        by_surface: dict[tuple[str, str], list[str | None]] = defaultdict(list)
        statuses: dict[tuple[str, str], str] = {}
        for ref in graph.references:
            by_surface[(ref.from_path, ref.surface)].append(ref.target_path)
            statuses[(ref.from_path, ref.surface)] = ref.status
        for (from_path, surface), targets in by_surface.items():
            status = statuses[(from_path, surface)]
            if status == "external":
                continue
            citing = index.address_at(urn, from_path)
            context = Context(index, urn, from_address=citing, as_of=_nrb_date(index, urn))
            results = parse_all(surface, context)
            if status == "resolved":
                expected = {NodeRef(urn, index.address_at(urn, t) or ()) for t in targets if t}
                ok = set(results) == expected and len(results) == len(expected)
            elif status == "cross_instrument":
                expected = linked.get((urn, from_path), set())
                refs = [r for r in results if isinstance(r, NodeRef)]
                ok = (
                    set(refs) == expected
                    if expected
                    else all(isinstance(r, Unresolved) for r in results)
                )
            else:
                ok = all(isinstance(r, Unresolved) for r in results)
            outcomes[f"{status}:{'ok' if ok else 'FAIL'}"] += 1
            if not ok:
                failures.append((urn, from_path, surface, status, targets, results))
    assert failures == []
    assert outcomes["resolved:ok"] > 50


def _nrb_date(index: CitationIndex, urn: str) -> datetime | None:
    return next(m.valid_from for m in index.nodes() if m.instrument.urn == urn)


def _cross_instrument_links(db: Connection) -> dict[tuple[str, str], set[NodeRef]]:
    rows = db.execute(
        text(
            "SELECT fi.urn AS from_instrument, f.path::text AS from_path,"
            "       ti.urn AS to_instrument, t.path::text AS to_path "
            "FROM node_edge e "
            "JOIN provision_node f ON f.id = e.from_node "
            "JOIN instrument fi ON fi.id = f.instrument_id "
            "JOIN provision_node t ON t.id = e.to_node "
            "JOIN instrument ti ON ti.id = t.instrument_id "
            "WHERE e.edge_type = 'refers_to' AND fi.id <> ti.id"
        )
    ).all()
    index = load_index(db)
    out: dict[tuple[str, str], set[NodeRef]] = defaultdict(set)
    for r in rows:
        address = index.address_at(r.to_instrument, r.to_path)
        assert address is not None
        out[(r.from_instrument, r.from_path)].add(NodeRef(r.to_instrument, address))
    return out


# ---------------------------------------------------------------- 3. temporal


def test_citations_spanning_the_amendment_resolve_to_different_nodes(
    db: Connection, index: CitationIndex
) -> None:
    amended = [m for m in index.nodes() if m.instrument.urn == ACT_URN and m.valid_to]
    assert amended, "the corpus has an amendment"
    before = min(m.valid_from for m in amended if m.valid_from) or ACT_AMENDED
    for old in amended:
        for lang in LANGS:
            citation = format(old, lang, "full")
            then = resolve(db, index, citation, as_of=before)
            now = resolve(db, index, citation, as_of=ACT_AMENDED)
            assert not isinstance(then, Ambiguous | Unresolved), citation
            assert then.node_id == old.id
            if isinstance(now, Ambiguous | Unresolved):
                assert isinstance(now, Unresolved)  # repealed by the amendment
            else:
                assert now.node_id != then.node_id, citation


def test_citations_to_unamended_provisions_resolve_to_the_same_node(
    db: Connection, index: CitationIndex
) -> None:
    lasting = [
        m
        for m in index.nodes()
        if m.instrument.urn == ACT_URN and m.valid_to is None and m.urn.endswith("@2081")
    ]
    assert lasting
    for node in lasting:
        citation = format(node, "ne", "full")
        then = resolve(db, index, citation, as_of=node.valid_from)
        now = resolve(db, index, citation, as_of=ACT_AMENDED)
        assert not isinstance(then, Ambiguous | Unresolved)
        assert not isinstance(now, Ambiguous | Unresolved)
        assert then.node_id == now.node_id == node.id


# ---------------------------------------------------------------- 4. no silent guessing

BRACKETED = ("subsection", "clause", "subclause")


def _step_readings(step: MetaStep, lang: Lang) -> set[tuple[int, int, str]]:
    """The (value, suffix, series class) a written ordinal can stand for."""
    ordinal = parse_ordinal(step.raw) if step.raw and step.kind not in ATTACHMENTS else None
    if ordinal is None:
        return {(step.value, step.suffix, "n")}
    written = ordinal if lang == "ne" else parse_ordinal(ordinal.latin()) or ordinal
    return {(o.value, o.suffix, series_class(o)) for o in readings(written)}


def denoted(index: CitationIndex, node: NodeMeta, lang: Lang) -> set[NodeRef]:
    """Every provision, in any instrument, the short citation of ``node`` can name.

    Worded levels (the section, a proviso) are fixed; a bracketed ordinal may
    be a sub-section or a clause, and ``(i)`` a letter or a numeral.
    """
    wanted = [_step_readings(step, lang) for step in node.steps]
    worded = [step.kind not in BRACKETED or i == 0 for i, step in enumerate(node.steps)]
    out = set()
    for urn in index.instrument_urns():
        for address in index.addresses(urn, node.valid_from):
            if len(address) != len(node.steps):
                continue
            if all(
                step[1:] in wanted[i]
                and (step[0] == node.steps[i].kind if worded[i] else step[0] in BRACKETED)
                for i, step in enumerate(address)
            ):
                out.add(NodeRef(urn, address))
    return out


def test_unstated_instrument_returns_every_candidate_and_never_chooses(
    index: CitationIndex,
) -> None:
    ambiguous = 0
    for node in index.nodes():
        for lang in LANGS:
            expected = denoted(index, node, lang)
            assert node.ref in expected
            result = parse(format(node, lang, "short"), Context(index, as_of=node.valid_from))
            if len(expected) > 1:
                ambiguous += 1
                assert isinstance(result, Ambiguous), (node.urn, lang, result)
                assert set(result.candidates) == expected
            else:
                assert result == node.ref
    assert ambiguous > 1000  # the directives all have a point 1, 2, ...


@settings(max_examples=500, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(pick=PICKS, seed=SEEDS)
def test_ambiguous_citations_never_return_a_node(
    index: CitationIndex, pick: int, seed: int
) -> None:
    node = _node(index, pick)
    citation = practitioner_form(node, random.Random(seed))  # noqa: S311
    result = parse(citation, Context(index, as_of=node.valid_from))
    holders = {
        NodeRef(urn, node.address)
        for urn in index.instrument_urns()
        if index.has(urn, node.address, node.valid_from)
    }
    if len(holders) > 1:  # several instruments have this provision: never pick one
        assert isinstance(result, Ambiguous), citation
        assert holders <= set(result.candidates)
    else:
        assert result == node.ref or (
            isinstance(result, Ambiguous) and node.ref in result.candidates
        ), citation
