"""Lexing: normalised pages → logical lines that keep their page and boxes.

A *line* is one printed line, or part of one when a second provision starts
on the same printed line (``३. शीर्षक : (१) ...``, ``१. (अ) ...``, or an
inline proviso ``... । तर, ...``). Every line keeps the page it is on and the
character offsets into that page, so a provision's page and bounding box are
derived from the source, never estimated.

Page furniture is dropped here: a line holding only a page number at the top
or bottom of a page.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from legal_ingest.models import BBox, NormalisedPage

from legal_graph.ordinals import digit_value

DANDA = "।"


@dataclass(frozen=True)
class Line:
    text: str
    """As printed (Devanagari digits kept), stripped."""
    page: int
    start: int
    """Offset of ``text`` in the page's text."""
    end: int
    box: BBox
    index: int = 0
    """Position in the document's line sequence."""

    @property
    def x0(self) -> float:
        return self.box.x0

    def cut(self, at: int) -> tuple["Line", "Line"]:
        """Split at character ``at`` of ``text``; both halves are stripped."""
        head, tail = self.text[:at], self.text[at:]
        head_end = self.start + len(head.rstrip())
        tail_start = self.start + at + (len(tail) - len(tail.lstrip()))
        return (
            Line(head.rstrip(), self.page, self.start, head_end, self.box, self.index),
            Line(tail.strip(), self.page, tail_start, self.end, self.box, self.index),
        )


def _is_page_number(text: str) -> bool:
    core = text.strip().strip("-–— ").strip()
    return digit_value(core) is not None


def page_lines(page: NormalisedPage) -> list[Line]:
    out: list[Line] = []
    offset = 0
    for raw in page.surface_text.split("\n"):
        stripped = raw.strip()
        if stripped:
            start = offset + len(raw) - len(raw.lstrip())
            end = start + len(stripped)
            out.append(Line(stripped, page.page_number, start, end, page.bbox_of(start, end)))
        offset += len(raw) + 1
    while out and _is_page_number(out[0].text):
        out.pop(0)
    while out and _is_page_number(out[-1].text):
        out.pop()
    return out


def document_lines(pages: Iterable[NormalisedPage]) -> list[Line]:
    """All lines of the pages in reading order, numbered."""
    lines = [line for page in pages for line in page_lines(page)]
    return [
        Line(line.text, line.page, line.start, line.end, line.box, i)
        for i, line in enumerate(lines)
    ]


def boxed(line: Line, pages: dict[int, NormalisedPage]) -> Line:
    """Recompute ``line.box`` from its offsets (after a cut)."""
    page = pages[line.page]
    box = page.bbox_of(line.start, line.end) if line.end > line.start else line.box
    return Line(line.text, line.page, line.start, line.end, box, line.index)


def page_index(pages: Sequence[NormalisedPage]) -> dict[int, NormalisedPage]:
    return {p.page_number: p for p in pages}
