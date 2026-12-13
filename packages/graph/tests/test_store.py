"""Publishing graphs: repeal and savings, cross-instrument links, closure, snapshot."""

import hashlib
from datetime import UTC, datetime

from legal_graph.build import InstrumentGraph, InstrumentMeta, build_instrument
from legal_graph.closure import closure
from legal_graph.lines import document_lines
from legal_graph.nrb import urn_scheme
from legal_graph.profiles import ACT
from legal_graph.store import graph_checksum, publish_corpus
from legal_graph.synthetic import pages_from_text
from sqlalchemy import Connection, text

URNS = urn_scheme("np-nrb/test-family")
START = datetime(2024, 1, 1, tzinfo=UTC)

OLD_ACT = """\
पुरानो अभिलेख ऐन, २०७०
१. संक्षिप्त नाम : यस ऐनको नाम पुरानो अभिलेख ऐन रहेको छ ।
२. अभिलेख राख्नु पर्ने : (१) प्रत्येक कार्यालयले अभिलेख राख्नु पर्नेछ ।
    (२) उपदफा (१) बमोजिमको अभिलेख तोकिए बमोजिम राख्नु पर्नेछ ।
"""

REPEAL_WITH_SAVINGS = """\
नयाँ अभिलेख ऐन, २०८१
१. संक्षिप्त नाम : यस ऐनको नाम नयाँ अभिलेख ऐन रहेको छ ।
२. खारेजी र बचाऊ : (१) पुरानो अभिलेख ऐन, २०७० खारेज गरिएको छ ।
    (२) उपदफा (१) बमोजिम खारेज भएको ऐन बमोजिम भए गरेका काम कारबाही यसै ऐन
        बमोजिम भए गरेको मानिनेछ ।
"""

REPEAL_ONLY = """\
नयाँ अभिलेख ऐन, २०८१
१. संक्षिप्त नाम : यस ऐनको नाम नयाँ अभिलेख ऐन रहेको छ ।
२. खारेजी : पुरानो अभिलेख ऐन, २०७० खारेज गरिएको छ ।
"""


def act(source: str, urn: str, year: int) -> InstrumentGraph:
    pages = pages_from_text(source)
    meta = InstrumentMeta(
        urn=urn, profile=ACT, instrument_type="act", version=str(year), year_bs=year
    )
    return build_instrument(document_lines(pages)[1:], meta, pages)


OLD_URN = URNS.act("पुरानो अभिलेख ऐन", 2070)


def statuses(conn: Connection) -> tuple[str, list[str]]:
    instrument = conn.execute(
        text("SELECT status FROM instrument WHERE urn = :u"), {"u": OLD_URN}
    ).scalar_one()
    nodes = conn.execute(
        text(
            "SELECT p.status FROM provision_node p JOIN instrument i ON i.id = p.instrument_id "
            "WHERE i.urn = :u ORDER BY p.path"
        ),
        {"u": OLD_URN},
    ).scalars()
    return instrument, list(nodes)


def test_savings_clause_makes_the_repealed_act_saved_and_deletes_nothing(conn: Connection) -> None:
    old = act(OLD_ACT, OLD_URN, 2070)
    new = act(REPEAL_WITH_SAVINGS, "np/act/2081/नयाँ-अभिलेख-ऐन", 2081)
    publish_corpus(conn, [old], urns=URNS, source_document_id=None, in_force_from=START)
    before = conn.execute(text("SELECT count(*) FROM provision_node")).scalar_one()

    publish_corpus(conn, [new], urns=URNS, source_document_id=None, in_force_from=START)

    instrument, nodes = statuses(conn)
    assert instrument == "saved"
    assert nodes == ["saved"] * len(old.nodes)  # every provision still there
    after = conn.execute(text("SELECT count(*) FROM provision_node")).scalar_one()
    assert after == before + len(new.nodes)
    edges = set(
        conn.execute(
            text(
                "SELECT f.urn, e.edge_type, t.urn FROM instrument_edge e "
                "JOIN instrument f ON f.id = e.from_instrument "
                "JOIN instrument t ON t.id = e.to_instrument"
            )
        ).all()
    )
    assert edges == {
        (new.meta.urn, "repeals", OLD_URN),
        (OLD_URN, "saved_by", new.meta.urn),
    }


def test_repeal_without_savings_marks_repealed(conn: Connection) -> None:
    old = act(OLD_ACT, OLD_URN, 2070)
    new = act(REPEAL_ONLY, "np/act/2081/नयाँ-अभिलेख-ऐन", 2081)
    publish_corpus(conn, [old, new], urns=URNS, source_document_id=None, in_force_from=START)
    instrument, nodes = statuses(conn)
    assert instrument == "repealed"
    assert nodes == ["repealed"] * len(old.nodes)


def test_repealed_instrument_not_in_the_corpus_gets_a_stub(conn: Connection) -> None:
    new = act(REPEAL_WITH_SAVINGS, "np/act/2081/नयाँ-अभिलेख-ऐन", 2081)
    publish_corpus(conn, [new], urns=URNS, source_document_id=None, in_force_from=START)
    instrument, nodes = statuses(conn)
    assert instrument == "saved"
    assert nodes == []


def test_deferred_flag_is_stored(conn: Connection) -> None:
    old = act(OLD_ACT, OLD_URN, 2070)
    publish_corpus(conn, [old], urns=URNS, source_document_id=None, in_force_from=START)
    flagged = conn.execute(
        text("SELECT citation_label_ne FROM provision_node WHERE deferred_to_rules")
    ).scalars()
    assert list(flagged) == ["दफा २(२)"]


def test_snapshot_closure_and_checksum(conn: Connection) -> None:
    old = act(OLD_ACT, OLD_URN, 2070)
    first = publish_corpus(conn, [old], urns=URNS, source_document_id=None, in_force_from=START)
    new = act(REPEAL_WITH_SAVINGS, "np/act/2081/नयाँ-अभिलेख-ऐन", 2081)
    second = publish_corpus(conn, [new], urns=URNS, source_document_id=None, in_force_from=START)

    snapshots = {
        row[0]: row[1] for row in conn.execute(text("SELECT id, status FROM index_snapshot"))
    }
    assert snapshots[first] == "superseded"
    assert snapshots[second] == "published"

    rows = conn.execute(text("SELECT urn, text_sha256, text_ne FROM provision_node")).all()
    for _, digest, body in rows:
        assert digest == hashlib.sha256(body.encode()).hexdigest()
    checksum, node_count = conn.execute(
        text("SELECT graph_checksum, node_count FROM index_snapshot WHERE id = :i"), {"i": second}
    ).one()
    assert checksum == graph_checksum([(u, d) for u, d, _ in rows])
    assert node_count == len(rows)

    reach: dict[str, int] = dict(
        conn.execute(
            text(
                "SELECT r.path::text, c.depth FROM node_closure c "
                "JOIN provision_node n ON n.id = c.node_id "
                "JOIN provision_node r ON r.id = c.reachable_id "
                "JOIN instrument i ON i.id = n.instrument_id "
                "WHERE c.snapshot_id = :s AND i.urn = :u AND n.path = 's2.ss2'"
            ),
            {"s": second, "u": OLD_URN},
        ).all()
    )
    # s2.ss2 → parent s2 (1), sibling s2.ss1 via parent and via refers_to (1)
    assert reach == {"s2": 1, "s2.ss1": 1}


def test_closure_depth_and_direction() -> None:
    edges = [
        ("a", "b", "parent"),
        ("b", "c", "parent"),
        ("c", "d", "parent"),
        ("d", "e", "parent"),
        ("x", "a", "refers_to"),
        ("a", "y", "explanation_of"),  # not a closure edge type
    ]
    reach = closure(["a", "x", "e"], edges)
    assert reach["a"] == {"b": 1, "c": 2, "d": 3}  # depth 3, and x refers to a: not followed back
    assert reach["x"] == {"a": 1, "b": 2, "c": 3}
    assert reach["e"] == {"d": 1, "c": 2, "b": 3}
