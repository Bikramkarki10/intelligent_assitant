"""Legacy Nepali font maps, keyed by family."""

from legal_ingest.fontmaps.base import FontMap
from legal_ingest.fontmaps.preeti import PREETI

FONT_MAPS: dict[str, FontMap] = {PREETI.family: PREETI}


def font_map_for(fontname: str) -> FontMap | None:
    """The map whose font-name signature matches ``fontname`` (subset prefix ignored)."""
    name = fontname.split("+", 1)[-1].lower()
    for font_map in FONT_MAPS.values():
        if any(sig in name for sig in font_map.font_name_signatures):
            return font_map
    return None


__all__ = ["FONT_MAPS", "FontMap", "font_map_for"]
