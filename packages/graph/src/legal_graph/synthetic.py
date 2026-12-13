"""Pages built from plain text, for tests and examples.

Each line's indentation (leading spaces) becomes its left edge: ``x0 = 72 +
6 * spaces``, so the indentation rules of the parser can be exercised without
a PDF. ``=== PAGE ===`` on its own line starts a new page.
"""

from legal_ingest.models import BBox, NormalisedPage, OffsetBox
from legal_ingest.numerals import normalise_digits

LEFT_MARGIN = 72.0
POINTS_PER_SPACE = 6.0
CHAR_WIDTH = 5.0
LINE_HEIGHT = 14.0
PAGE_BREAK = "=== PAGE ==="


def page_from_text(text: str, page_number: int = 1) -> NormalisedPage:
    surface_lines: list[str] = []
    boxes: list[OffsetBox] = []
    offset = 0
    for row, raw in enumerate(text.split("\n")):
        indent = len(raw) - len(raw.lstrip(" "))
        line = raw.strip()
        top = 72.0 + row * LINE_HEIGHT
        x0 = LEFT_MARGIN + POINTS_PER_SPACE * indent
        if line:
            for i in range(len(line)):
                left = x0 + i * CHAR_WIDTH
                boxes.append(
                    OffsetBox(
                        start=offset + i,
                        end=offset + i + 1,
                        bbox=BBox(x0=left, top=top, x1=left + CHAR_WIDTH, bottom=top + 10.0),
                    )
                )
        end = offset + len(line)
        # the newline (or an empty line) gets a zero-width box at the line end
        boxes.append(
            OffsetBox(
                start=end,
                end=end + 1,
                bbox=BBox(x0=x0, top=top, x1=x0, bottom=top + 10.0),
            )
        )
        surface_lines.append(line)
        offset = end + 1
    surface = "\n".join(surface_lines) + "\n"
    return NormalisedPage(
        page_number=page_number,
        width=595.0,
        height=842.0,
        extraction_path="text_layer",
        encoding_path="unicode",
        text=normalise_digits(surface),
        surface_text=surface,
        offset_boxes=boxes,
        confidence=1.0,
        flagged_spans=[],
        rewrites=[],
    )


def pages_from_text(text: str) -> list[NormalisedPage]:
    return [
        page_from_text(chunk.strip("\n"), n)
        for n, chunk in enumerate(text.split(PAGE_BREAK), start=1)
    ]
