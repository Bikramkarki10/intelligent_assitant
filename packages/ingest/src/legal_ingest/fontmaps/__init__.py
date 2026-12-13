"""Legacy Nepali font maps, keyed by family."""

from legal_ingest.fontmaps.base import FontMap
from legal_ingest.fontmaps.bishall import BISHALL
from legal_ingest.fontmaps.fontasy_himali import FONTASY_HIMALI
from legal_ingest.fontmaps.preeti import PREETI

FONT_MAPS: dict[str, FontMap] = {m.family: m for m in (PREETI, BISHALL, FONTASY_HIMALI)}

# Nepali legacy fonts with no map yet. Text in them is ASCII-looking garbage;
# it must be flagged, never passed through as if it were real text.
UNSUPPORTED_LEGACY_FONTS = (
    "himalb",
    "himali",
    "pcs nepali",
    "sagarmatha",
    "ganess",
    "aakriti",
    "shangrila",
    "kanchan",
    "navjeevan",
    "nepali",
    "devanagari new",
)


def unsupported_legacy_font(fontname: str) -> str | None:
    """The legacy family name if ``fontname`` is a known Nepali legacy font without a map."""
    name = fontname.split("+", 1)[-1].lower()
    if font_map_for(fontname) is not None or "unicode" in name:
        return None
    return next((sig for sig in UNSUPPORTED_LEGACY_FONTS if sig in name), None)


def font_map_for(fontname: str) -> FontMap | None:
    """The map whose font-name signature matches ``fontname`` (subset prefix ignored)."""
    name = fontname.split("+", 1)[-1].lower()
    for font_map in FONT_MAPS.values():
        if any(sig in name for sig in font_map.font_name_signatures):
            return font_map
    return None


__all__ = ["FONT_MAPS", "FontMap", "font_map_for", "unsupported_legacy_font"]
