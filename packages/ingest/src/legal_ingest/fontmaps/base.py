"""Generic engine for legacy Devanagari font maps.

Legacy fonts (Preeti, Kantipur, ...) put Devanagari glyphs on ASCII/Latin-1
code points and store text in *visual* glyph order. Converting a run is:

1. map code points to Unicode, longest key first. Keys may span several
   glyphs (``cf`` = अ + ा-bar = आ). The pre-base i-matra and the reph map to
   placeholders, because they still sit in their visual position;
2. move each pre-base ि after the consonant cluster it is drawn in front of;
3. move each reph before the syllable it is drawn above;
4. move anusvara/candrabindu typed before a matra to after it, and a matra
   typed between a half-form and its full consonant to after the cluster;
5. NFC.

Every character keeps the origins of the glyphs it came from. Code points the
map does not know are kept as they are and reported, never guessed.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field

from legal_ingest.anchored import AnchoredChar, AnchoredText, Origin, nfc
from legal_ingest.devanagari import (
    I_MATRA,
    MODIFIERS,
    NUKTA,
    RA,
    VIRAMA,
    is_consonant,
    is_matra,
)

PRE_BASE_I = ""  # placeholder: ि still in front of its cluster
REPH_MARK = ""  # placeholder: र् still after its syllable
HOOK = ""  # placeholder: the `m` hook that completes a glyph to its left
PASSTHROUGH = frozenset(" \n\t")


@dataclass(frozen=True)
class Conversion:
    text: AnchoredText
    unmapped: tuple[int, ...]
    """Offsets in ``text`` of code points the map did not know (kept unchanged)."""


@dataclass(frozen=True)
class FontMap:
    family: str
    font_name_signatures: tuple[str, ...]
    glyphs: Mapping[str, str]
    common_words: frozenset[str] = field(default=frozenset())
    """Frequent words, used to recognise this encoding when the font name is not known."""

    @property
    def _max_key(self) -> int:
        return max(len(k) for k in self.glyphs)

    def convert(self, run: AnchoredText) -> Conversion:
        mapped, unmapped_chars = self._map(run)
        chars = _attach_hooks(mapped)
        chars = _join_half_form_and_bar(chars)
        chars = _move_pre_base_i(chars)
        chars = _move_reph(chars)
        chars = _move_modifiers_after_matras(chars)
        chars = _move_matra_after_half_form_cluster(chars)
        chars = _collapse_stacked_duplicates(chars)
        chars = _compose_split_o_au(chars)
        chars = _visarga_as_colon(chars)
        for i, char in enumerate(chars):  # a hook with nothing to complete is unknown
            if char.char == HOOK:
                chars[i] = AnchoredChar("m", char.origin)
                unmapped_chars.add(chars[i])
        text = nfc(AnchoredText(tuple(chars)))
        unmapped = tuple(i for i, c in enumerate(text) if c in unmapped_chars)
        return Conversion(text=text, unmapped=unmapped)

    def _map(self, run: AnchoredText) -> tuple[list[AnchoredChar], set[AnchoredChar]]:
        out: list[AnchoredChar] = []
        unmapped: set[AnchoredChar] = set()
        raw = run.text
        i = 0
        while i < len(raw):
            for size in range(min(self._max_key, len(raw) - i), 0, -1):
                key = raw[i : i + size]
                if key in self.glyphs:
                    origin = run.origin_of(i, i + size)
                    out.extend(AnchoredChar(c, origin) for c in self.glyphs[key])
                    i += size
                    break
            else:
                char = run[i]
                out.append(char)
                if char.char not in PASSTHROUGH:
                    unmapped.add(char)
                i += 1
        return out, unmapped


def _cluster_end(chars: list[AnchoredChar], start: int) -> int:
    """End of the consonant cluster starting at ``start`` (C[़](्C[़])*), or start if none."""
    if start >= len(chars) or not is_consonant(chars[start].char):
        return start
    i = start + 1
    while True:
        if i < len(chars) and chars[i].char == NUKTA:
            i += 1
        if i + 1 < len(chars) and chars[i].char == VIRAMA and is_consonant(chars[i + 1].char):
            i += 2
            continue
        return i


def _cluster_start(chars: list[AnchoredChar], end: int) -> int:
    """Start of the syllable ending just before ``end``: (C[़]्)*C[़] then matras/modifiers."""
    i = end
    while i > 0 and (is_matra(chars[i - 1].char) or chars[i - 1].char in MODIFIERS):
        i -= 1
    if i > 0 and chars[i - 1].char == NUKTA:
        i -= 1
    if i == 0 or not is_consonant(chars[i - 1].char):
        return end  # no host: leave the reph where it is
    i -= 1
    while i >= 2 and chars[i - 1].char == VIRAMA and is_consonant(chars[i - 2].char):
        i -= 2
    return i


def _move_pre_base_i(chars: list[AnchoredChar]) -> list[AnchoredChar]:
    out = list(chars)
    i = 0
    while i < len(out):
        if out[i].char == PRE_BASE_I:
            mark = out.pop(i)
            end = _cluster_end(out, i)
            out.insert(end, AnchoredChar(I_MATRA, mark.origin))
            i = end + 1
        else:
            i += 1
    return out


def _move_reph(chars: list[AnchoredChar]) -> list[AnchoredChar]:
    out = list(chars)
    i = 0
    while i < len(out):
        if out[i].char == REPH_MARK:
            mark = out.pop(i)
            start = _cluster_start(out, i)
            out[start:start] = [AnchoredChar(RA, mark.origin), AnchoredChar(VIRAMA, mark.origin)]
            i += 2
        else:
            i += 1
    return out


def _move_modifiers_after_matras(chars: list[AnchoredChar]) -> list[AnchoredChar]:
    out = list(chars)
    i = 0
    while i + 1 < len(out):
        if out[i].char in "ँं" and is_matra(out[i + 1].char):
            out[i], out[i + 1] = out[i + 1], out[i]
            i = max(i - 1, 0)
        else:
            i += 1
    return out


def _move_matra_after_half_form_cluster(chars: list[AnchoredChar]) -> list[AnchoredChar]:
    out = list(chars)
    i = 1
    while i < len(out):
        if out[i - 1].char == VIRAMA and is_matra(out[i].char):
            j = i
            while j < len(out) and is_matra(out[j].char):
                j += 1
            end = _cluster_end(out, j)
            if end > j:
                matras = out[i:j]
                out[i:end] = out[j:end] + matras
        i += 1
    return out


def origin_union(chars: list[AnchoredChar]) -> Origin:
    return frozenset().union(*(c.origin for c in chars))


_HOOKED = {"प": "फ", "भ": "झ", "उ": "ऊ"}


def _attach_hooks(chars: list[AnchoredChar]) -> list[AnchoredChar]:
    """The hook glyph completes the nearest letter to its left: प→फ, भ→झ, उ→ऊ,
    प्→फ्, त्र→क्र, त्त→क्त. Matras, modifiers and a reph may sit between them
    (``cfk"m`` = आफू, ``dfk{mt`` = मार्फत)."""
    out = list(chars)
    i = 0
    while i < len(out):
        if out[i].char != HOOK:
            i += 1
            continue
        j = i - 1
        while j >= 0 and (
            is_matra(out[j].char)
            or out[j].char in MODIFIERS
            or out[j].char in (REPH_MARK, PRE_BASE_I)
        ):
            j -= 1
        target = None
        if j >= 0 and out[j].char in _HOOKED:
            target, letter = j, _HOOKED[out[j].char]
        elif j >= 1 and out[j].char == VIRAMA and out[j - 1].char == "प":
            target, letter = j - 1, "फ"
        elif (
            j >= 2 and out[j - 1].char == VIRAMA and out[j - 2].char == "त" and out[j].char in "रत"
        ):
            target, letter = j - 2, "क"
        if target is None:
            i += 1
            continue
        hook = out.pop(i)
        out[target] = AnchoredChar(letter, out[target].origin | hook.origin)
    return out


def _merge(a: AnchoredChar, b: AnchoredChar, char: str) -> AnchoredChar:
    return AnchoredChar(char, a.origin | b.origin)


def _join_half_form_and_bar(chars: list[AnchoredChar]) -> list[AnchoredChar]:
    """A half form followed by the ा-bar glyph draws the full letter: थ् + ा = थ.

    Typists build full letters this way (``Yf`` = थ, ``0f`` = ण); real text
    such as ``cj:Yffdf`` (अवस्थामा) depends on it.
    """
    out: list[AnchoredChar] = []
    for char in chars:
        if char.char == "ा" and out and out[-1].char == VIRAMA:
            virama = out.pop()
            if out:  # the bar completes the consonant before the virama
                out[-1] = AnchoredChar(out[-1].char, out[-1].origin | virama.origin | char.origin)
            continue
        out.append(char)
    return out


_STACKED = frozenset("ेैुूृंँ्")  # े ै ु ू ृ ं ँ ्


def _collapse_stacked_duplicates(chars: list[AnchoredChar]) -> list[AnchoredChar]:
    """Signs drawn on top of each other look identical when typed twice (``]]``).

    Real legacy documents contain such invisible doubles (गरेकोे); they are an
    artefact of the encoding, so one copy is kept.
    """
    out: list[AnchoredChar] = []
    for char in chars:
        if out and char.char in _STACKED and out[-1].char == char.char:
            out[-1] = _merge(out[-1], char, char.char)
            continue
        out.append(char)
    return out


def _compose_split_o_au(chars: list[AnchoredChar]) -> list[AnchoredChar]:
    """ा-bar plus a top sign is ो/ौ, also when a reph was typed between them (``csf{]``)."""
    out: list[AnchoredChar] = []
    for char in chars:
        if out and out[-1].char == "ा" and char.char in ("े", "ै"):
            out[-1] = _merge(out[-1], char, "ो" if char.char == "े" else "ौ")
            continue
        if out and (out[-1].char, char.char) in (("ो", "े"), ("ौ", "ै")):
            out[-1] = _merge(out[-1], char, out[-1].char)  # ो already carries the े stroke
            continue
        out.append(char)
    return out


def _visarga_as_colon(chars: list[AnchoredChar]) -> list[AnchoredChar]:
    """Legacy fonts type the colon with the visarga key; with no letter before it, it is ':'."""
    out = list(chars)
    for i, char in enumerate(out):
        if char.char == "ः":
            previous = out[i - 1].char if i else " "
            if not (
                is_consonant(previous)
                or is_matra(previous)
                or previous == NUKTA
                or "ऄ" <= previous <= "औ"
                or previous in MODIFIERS
            ):
                out[i] = AnchoredChar(":", char.origin)
    return out
