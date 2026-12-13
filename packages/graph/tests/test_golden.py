"""Real directives parse to exactly the reviewed node trees."""

import json
from pathlib import Path

import pytest
from legal_graph.build import InstrumentGraph
from legal_graph.corpus import NRB_PDF
from legal_graph.goldens import GOLDENS, build_goldens, render

TESTS = Path(__file__).parent


@pytest.fixture(scope="module")
def graphs() -> dict[str, InstrumentGraph]:
    return build_goldens((TESTS / NRB_PDF).read_bytes())


@pytest.mark.parametrize("name", [g.name for g in GOLDENS])
def test_tree_reproduces_the_golden_file_exactly(
    graphs: dict[str, InstrumentGraph], name: str
) -> None:
    expected = (TESTS / "golden" / f"{name}.json").read_text(encoding="utf-8")
    actual = render(graphs[name])
    if actual != expected:  # a readable first difference before the full diff
        want, got = json.loads(expected), json.loads(actual)
        for key in ("instrument", "nodes", "edges", "references", "relations", "exceptions"):
            for i, (w, g) in enumerate(zip(want[key], got[key], strict=False)):
                assert g == w, f"{key}[{i}] differs"
            assert len(got[key]) == len(want[key]), f"{key}: {len(got[key])} != {len(want[key])}"
    assert actual == expected


def test_every_golden_directive_repeals_its_predecessor_and_saves_it(
    graphs: dict[str, InstrumentGraph],
) -> None:
    for golden in GOLDENS:
        relations = {
            (r.edge_type, r.citation["number"], r.citation["year"])
            for r in graphs[golden.name].relations
        }
        assert relations == {
            ("repeals", golden.number, 2079),
            ("saved_by", golden.number, 2079),
        }


def test_every_printed_line_lands_in_exactly_one_node_or_the_preamble(
    graphs: dict[str, InstrumentGraph],
) -> None:
    for name, graph in graphs.items():
        assert graph.uncovered() == [], name
