"""Nepal Rastra Bank unified directives: splitting, metadata, URNs.

A unified directive (एकीकृत निर्देशन) is a yearly compilation of numbered
directives. Each directive is an instrument: ``<family>/<year>/<number>``,
e.g. ``np-nrb/unified-directive/microfinance-d/2081/15``. Directives of an
earlier year's compilation, which the repeal clauses cite as ``निर्देशन नं.
१५/०७९``, live in the same family under their own year.
"""

from collections.abc import Sequence

from legal_ingest.models import NormalisedPage

from legal_graph.build import InstrumentGraph, InstrumentMeta, build_instrument
from legal_graph.lines import document_lines
from legal_graph.profiles import DIRECTIVE
from legal_graph.split import split_directives
from legal_graph.store import UrnScheme

MICROFINANCE_D = "np-nrb/unified-directive/microfinance-d"
"""Directives to class “घ” licensed microfinance financial institutions."""

COMPILATION_TITLES = {MICROFINANCE_D: ("एकीकृत निर्देशन (“घ” वर्ग)", "Unified Directive (Class D)")}
_DEVANAGARI = "०१२३४५६७८९"


def _deva(n: int, width: int = 0) -> str:
    return "".join(_DEVANAGARI[int(d)] for d in str(n).zfill(width))


def citation_titles(family: str, number: int, year: int) -> tuple[str, str]:
    """``एकीकृत निर्देशन (“घ” वर्ग), २०८१ को निर्देशन नं. १/०८१`` and its English form."""
    ne, en = COMPILATION_TITLES.get(family, ("एकीकृत निर्देशन", "Unified Directive"))
    return (
        f"{ne}, {_deva(year)} को निर्देशन नं. {_deva(number)}/{_deva(year % 1000, 3)}",
        f"{en}, {year}, Directive No. {number}/{year % 1000:03d}",
    )


def directive_urn(family: str, number: int, year: int) -> str:
    return f"{family}/{year}/{number}"


def urn_scheme(family: str) -> UrnScheme:
    return UrnScheme(
        directive=lambda number, year: directive_urn(family, number, year),
        act=lambda title, year: f"np/act/{year}/{title.replace(' ', '-')}",
    )


def directive_graphs(
    pages: Sequence[NormalisedPage], *, family: str = MICROFINANCE_D
) -> list[InstrumentGraph]:
    """Every directive in ``pages``, parsed."""
    graphs = []
    for directive in split_directives(document_lines(pages)):
        cite_ne, cite_en = citation_titles(family, directive.number.value, directive.year)
        meta = InstrumentMeta(
            urn=directive_urn(family, directive.number.value, directive.year),
            profile=DIRECTIVE,
            instrument_type="directive",
            version=str(directive.year),
            title_ne=directive.title.text if directive.title else None,
            year_bs=directive.year,
            number=directive.number.value,
            citation_title_ne=cite_ne,
            citation_title_en=cite_en,
        )
        graphs.append(build_instrument(directive.body, meta, pages))
    return graphs
