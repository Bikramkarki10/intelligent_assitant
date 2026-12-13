"""Splitting a compilation into its instruments.

The NRB unified directive is one PDF holding many directives. Each starts
with the bank's letterhead and a heading line ``निर्देशन नं. N/YYY`` on its
own, followed by a title line. The letterhead lines are found by repetition:
lines that sit just above most headings are furniture, not the end of the
previous directive, provided they are on the heading's own page (every
directive in the compilation closes with the same savings clause, which also
repeats above each heading, one page earlier). Text before the first heading
(cover, table of contents) belongs to no directive, nor does the
compilation's closing annex of forms and schedules, which starts at its own
divider heading (``निर्देशन फारामहरु तथा अनुसूचीहरु``).
"""

from collections import Counter
from dataclasses import dataclass

from legal_graph.lines import Line
from legal_graph.ordinals import Ordinal, digit_value, parse_ordinal

LETTERHEAD_WINDOW = 5
ANNEX_HEADINGS = ("निर्देशन फारामहरु तथा अनुसूचीहरु", "निर्देशन फारामहरू तथा अनुसूचीहरू")


@dataclass(frozen=True)
class DirectiveText:
    number: Ordinal
    year: int
    """Bikram Sambat year from the heading's suffix: ``०८१`` → 2081."""
    heading: Line
    title: Line | None
    body: list[Line]


def directive_heading(text: str) -> tuple[Ordinal, int] | None:
    """``निर्देशन नं. १/०८१`` as the whole line → (1, 2081)."""
    if not text.startswith("निर्देशन"):
        return None
    rest = text[len("निर्देशन") :].strip()
    for label in ("नं.", "नं"):
        if rest.startswith(label):
            rest = rest[len(label) :].strip()
            break
    else:
        return None
    if "/" not in rest:
        return None
    number_text, year_text = (part.strip() for part in rest.split("/", 1))
    number = parse_ordinal(number_text)
    year = digit_value(year_text)
    if number is None or year is None or len(year_text) != 3:
        return None
    return number, 2000 + year


def split_directives(lines: list[Line]) -> list[DirectiveText]:
    headings = [i for i, line in enumerate(lines) if directive_heading(line.text)]
    annex = next(
        (
            i
            for i, line in enumerate(lines)
            if headings and i > headings[-1] and line.text.strip() in ANNEX_HEADINGS
        ),
        len(lines),
    )
    above = Counter(
        text
        for i in headings
        for text in {lines[j].text for j in range(max(0, i - LETTERHEAD_WINDOW), i)}
    )
    letterhead = {text for text, n in above.items() if n >= max(2, len(headings) // 2)}
    out: list[DirectiveText] = []
    for n, i in enumerate(headings):
        end = headings[n + 1] if n + 1 < len(headings) else annex
        if end < len(lines):  # strip the next directive's letterhead, on its own page
            next_page = lines[end].page
            while (
                end > i + 1
                and lines[end - 1].page == next_page
                and lines[end - 1].text in letterhead
            ):
                end -= 1
        found = directive_heading(lines[i].text)
        if found is None:  # pragma: no cover - headings were selected by this test
            raise ValueError(lines[i].text)
        title = lines[i + 1] if i + 1 < end else None
        out.append(DirectiveText(found[0], found[1], lines[i], title, lines[i + 2 : end]))
    return out
