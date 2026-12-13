"""Text whose every character remembers which source glyphs produced it.

Every repair step (font-map conversion, reordering, NFC, lexicon correction)
maps an ``AnchoredText`` to a new one. Characters move and merge, but each
output character keeps a non-empty set of source-glyph indices, so any offset
in the final text resolves to the bounding boxes of the glyphs it came from.
"""

import unicodedata
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field

Origin = frozenset[int]


@dataclass(frozen=True)
class AnchoredChar:
    char: str
    origin: Origin

    def __post_init__(self) -> None:
        if len(self.char) != 1:
            raise ValueError(f"one code point per AnchoredChar, got {self.char!r}")
        if not self.origin:
            raise ValueError(f"character {self.char!r} has no source glyph")


@dataclass(frozen=True)
class AnchoredText(Sequence[AnchoredChar]):
    chars: tuple[AnchoredChar, ...] = field(default=())

    @classmethod
    def build(cls, items: Iterable[tuple[str, Origin]]) -> "AnchoredText":
        """From (string, origin) pairs; each code point of the string gets the origin."""
        return cls(tuple(AnchoredChar(c, origin) for text, origin in items for c in text))

    @property
    def text(self) -> str:
        return "".join(c.char for c in self.chars)

    def origin_of(self, start: int, end: int) -> Origin:
        return frozenset().union(*(c.origin for c in self.chars[start:end]))

    def __len__(self) -> int:
        return len(self.chars)

    def __iter__(self) -> Iterator[AnchoredChar]:
        return iter(self.chars)

    def __getitem__(self, index: int) -> AnchoredChar:  # type: ignore[override]
        return self.chars[index]

    def __add__(self, other: "AnchoredText") -> "AnchoredText":
        return AnchoredText(self.chars + other.chars)

    def slice(self, start: int, end: int) -> "AnchoredText":
        return AnchoredText(self.chars[start:end])


def nfc(text: AnchoredText) -> AnchoredText:
    """NFC-normalise, keeping origins: a changed cluster's chars share the cluster's origin."""
    out: list[AnchoredChar] = []
    i = 0
    chars = text.chars
    while i < len(chars):
        j = i + 1
        while j < len(chars) and unicodedata.combining(chars[j].char):
            j += 1
        raw = "".join(c.char for c in chars[i:j])
        normal = unicodedata.normalize("NFC", raw)
        if normal == raw:
            out.extend(chars[i:j])
        else:
            origin = text.origin_of(i, j)
            out.extend(AnchoredChar(c, origin) for c in normal)
        i = j
    return AnchoredText(tuple(out))


def replace(text: AnchoredText, start: int, end: int, new: str) -> AnchoredText:
    """Replace ``text[start:end]`` with ``new``; new characters inherit the span's origin.

    Used for edit-distance-1 lexicon corrections, where the span is one token.
    """
    if start >= end:
        raise ValueError("replace needs a non-empty span")
    origin = text.origin_of(start, end)
    middle = tuple(AnchoredChar(c, origin) for c in new)
    return AnchoredText(text.chars[:start] + middle + text.chars[end:])
