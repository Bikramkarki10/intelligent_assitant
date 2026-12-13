"""Fontasy Himali, partially: only what is evidenced on real text.

In the NRB unified directive (2081) this font sets list numbers and page
numbers. Rendered, its ASCII digits are Devanagari digits (the table of
contents reads १. २. ... with page numbers ७, १२, १५). Its letters are not
mapped: they are reported as unmapped and flagged.
"""

from legal_ingest.fontmaps.base import FontMap

FONTASY_HIMALI = FontMap(
    family="fontasy_himali",
    font_name_signatures=("fontasy himali", "fontasyhimali"),
    glyphs={
        **dict(zip("0123456789", "०१२३४५६७८९", strict=True)),
        ".": ".",
        "(": "(",
        ")": ")",
        "+": "+",
    },
)
