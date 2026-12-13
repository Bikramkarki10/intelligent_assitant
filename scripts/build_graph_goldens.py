"""Regenerate the graph golden files from the NRB PDF.

Writes ``<name>.json`` (what the test reproduces exactly) and
``<name>.review.md`` (a sheet for a human spot-check) for each golden.
Review every changed node against the printed text before committing:
``make graph-goldens``.
"""

from pathlib import Path

from legal_graph.corpus import NRB_PDF
from legal_graph.goldens import GOLDENS, build_goldens, render, review_sheet

TESTS = Path(__file__).resolve().parents[1] / "packages" / "graph" / "tests"


def main() -> None:
    graphs = build_goldens((TESTS / NRB_PDF).read_bytes())
    for golden in GOLDENS:
        graph = graphs[golden.name]
        path = TESTS / "golden" / f"{golden.name}.json"
        path.write_text(render(graph), encoding="utf-8", newline="\n")
        sheet = TESTS / "golden" / f"{golden.name}.review.md"
        sheet.write_text(review_sheet(graph, golden.pages), encoding="utf-8", newline="\n")
        print(f"{path.relative_to(TESTS.parents[2])}: {len(graph.nodes)} nodes")


if __name__ == "__main__":
    main()
