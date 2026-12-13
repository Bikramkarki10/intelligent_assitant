"""``GET /citation/resolve`` against a scratch database holding committed data.

The route reads through its own engine, so the corpus is committed to a
database of its own rather than written inside a rolled-back test transaction.
"""

import socket
import statistics
import subprocess
import sys
import time
from collections.abc import Callable, Iterator

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from legal_graph.build import InstrumentGraph
from legal_graph.citation import LANGS, STYLES, format
from legal_graph.citation_index import load_index
from legal_graph.corpus import (
    ACT_AMENDED,
    ACT_ENACTED,
    ACT_URN,
    act_versions,
    english_act,
    publish_citation_corpus,
)
from legal_graph.db import make_engine
from legal_graph.store import persist_instrument, publish_snapshot
from sqlalchemy import Connection

RESOLVE = "/citation/resolve"
MODEL_PACKAGES = {"anthropic", "openai", "legal_generation", "torch", "transformers"}


def _pointed_at(
    app: FastAPI,
    client: TestClient,
    scratch_database: Callable[[str], tuple[str, Config]],
    suffix: str,
    load: Callable[[Connection], None],
) -> Iterator[TestClient]:
    """The session's app and client, reading from a scratch database for a while.

    A second app is not created: OpenTelemetry instrumentors are process-wide,
    and the first app to instrument SQLAlchemy would keep it.
    """
    url, alembic = scratch_database(suffix)
    command.upgrade(alembic, "head")
    engine = make_engine(url)
    with engine.begin() as conn:
        load(conn)
    original = app.state.engine
    app.state.engine = engine
    app.state.citation_index = None
    try:
        yield client
    finally:
        app.state.engine = original
        app.state.citation_index = None
        engine.dispose()


def _acts(conn: Connection) -> None:
    enacted, amended = act_versions()
    for graph in (enacted, english_act()):
        persist_instrument(conn, graph, source_document_id=None, in_force_from=ACT_ENACTED)
    persist_instrument(conn, amended, source_document_id=None, in_force_from=ACT_AMENDED)
    publish_snapshot(conn)


@pytest.fixture(scope="module")
def acts(
    app: FastAPI, client: TestClient, scratch_database: Callable[[str], tuple[str, Config]]
) -> Iterator[TestClient]:
    yield from _pointed_at(app, client, scratch_database, "citation_api", _acts)


def test_resolve_returns_node_closure_label_and_anchor(acts: TestClient) -> None:
    response = acts.get(
        RESOLVE, params={"q": "दफा ३(२)(ख)", "instrument": ACT_URN, "as_of": "2025-09-01"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "resolved"
    assert body["node"]["urn"] == f"{ACT_URN}#ch2.s3.ss2.cl2@2081"
    assert body["citation"]["ne"]["short"] == "दफा ३(२)(ख)"
    assert body["citation"]["en"]["full"] == (
        "section 3, sub-section (2), clause (b) of Public Records Act, 2081"
    )
    assert body["anchor"]["page"] == 1
    assert body["anchor"]["boxes"]
    assert [n["urn"] for n in body["closure"]["provisos"]] == [f"{ACT_URN}#ch2.s3.ss2.cl2.pv1@2081"]
    assert [n["urn"] for n in body["closure"]["penalties"]] == [f"{ACT_URN}#ch2.s5@2081"]


def test_full_citation_needs_no_instrument_parameter(acts: TestClient) -> None:
    response = acts.get(RESOLVE, params={"q": "Public Records Act, 2081, s. 4(1)"})
    assert response.status_code == 200
    assert response.json()["node"]["urn"] == f"{ACT_URN}#ch2.s4.ss1@2082"


def test_as_of_selects_the_version_in_force(acts: TestClient) -> None:
    q = {"q": "सार्वजनिक अभिलेख ऐन, २०८१ को दफा ४(१)"}
    before = acts.get(RESOLVE, params={**q, "as_of": "2025-01-01"}).json()
    after = acts.get(RESOLVE, params={**q, "as_of": "2025-09-01"}).json()
    assert before["node"]["urn"].endswith("@2081")
    assert after["node"]["urn"].endswith("@2082")
    assert before["node"]["in_force"]["to"] == after["node"]["in_force"]["from"]


def test_ambiguous_citation_lists_candidates_and_selects_none(acts: TestClient) -> None:
    response = acts.get(RESOLVE, params={"q": "दफा ३", "as_of": "2025-09-01"})
    assert response.status_code == 300
    body = response.json()
    assert body["status"] == "ambiguous"
    assert "node" not in body
    assert {c["instrument"] for c in body["candidates"]} == {
        ACT_URN,
        "np/act/2081/public-records-en",
    }
    assert all(c["citation"]["ne"] and c["citation"]["en"] for c in body["candidates"])


def test_unresolvable_citation_is_404_with_a_reason(acts: TestClient) -> None:
    response = acts.get(RESOLVE, params={"q": "दफा ९९", "instrument": ACT_URN})
    assert response.status_code == 404
    assert response.json() == {"status": "unresolved", "reason": "no provision matches 'दफा ९९'"}


def test_malformed_as_of_is_422(acts: TestClient) -> None:
    response = acts.get(RESOLVE, params={"q": "दफा ३", "as_of": "last tuesday"})
    assert response.status_code == 422


def test_resolve_makes_no_network_call(acts: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """A model would be a network call; the lookup must not make one."""

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("network call on the resolve path")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    response = acts.get(RESOLVE, params={"q": "दफा ३(२)(ख)", "instrument": ACT_URN})
    assert response.status_code == 200


def test_no_model_client_is_imported_by_the_api() -> None:
    code = (
        "import sys, legal_api.app, legal_api.citation, legal_graph.citation_service\n"
        "print(sorted({m.split('.')[0] for m in sys.modules}))"
    )
    loaded = subprocess.run(  # noqa: S603 - our own interpreter, fixed code
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    ).stdout
    assert not MODEL_PACKAGES & set(eval(loaded))  # noqa: S307 - a printed list literal


# ---------------------------------------------------------------- latency (whole corpus)


@pytest.fixture(scope="module")
def corpus_client(
    app: FastAPI,
    client: TestClient,
    scratch_database: Callable[[str], tuple[str, Config]],
    nrb_directives: list[InstrumentGraph],
) -> Iterator[TestClient]:
    yield from _pointed_at(
        app,
        client,
        scratch_database,
        "citation_corpus",
        lambda conn: publish_citation_corpus(conn, nrb_directives),
    )


@pytest.mark.invariant
def test_resolve_p99_is_under_one_second(corpus_client: TestClient) -> None:
    app = corpus_client.app
    engine = app.state.engine  # type: ignore[attr-defined]
    with engine.connect() as conn:
        nodes = sorted(load_index(conn).nodes(), key=lambda m: m.urn)
    queries: list[dict[str, str]] = []
    for i, node in enumerate(nodes[::3]):
        style = STYLES[i % 3]
        query = {
            "q": format(node, LANGS[i % 2], style),
            "as_of": (node.valid_from or ACT_ENACTED).isoformat(),
        }
        if style == "short":  # names no instrument; read under the node's own
            query["instrument"] = node.instrument.urn
        queries.append(query)
    queries += [{"q": "बुँदा १"}, {"q": "दफा ३"}, {"q": "दफा ९९९"}] * 20  # 300 and 404 paths
    corpus_client.get(RESOLVE, params=queries[0])  # builds the cached index
    timings = []
    statuses = []
    for params in queries:
        start = time.perf_counter()
        response = corpus_client.get(RESOLVE, params=params)
        timings.append(time.perf_counter() - start)
        statuses.append(response.status_code)
    p99 = statistics.quantiles(timings, n=100)[98]
    print(
        f"\n{len(timings)} requests: p50 {statistics.median(timings) * 1000:.1f} ms, "
        f"p99 {p99 * 1000:.1f} ms, max {max(timings) * 1000:.1f} ms"
    )
    assert statuses.count(200) == len(queries) - 60
    assert p99 < 1.0
