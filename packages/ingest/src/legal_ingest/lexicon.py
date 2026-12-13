"""Nepali legal wordlist with exact edit-distance-1 lookup.

Seeded from the definitions sections (परिभाषा) of ingested acts: the defined
terms and the words of their definitions.
"""

import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path

from legal_ingest.devanagari import is_devanagari

_DEFINITIONS_HEADING = re.compile(r"परिभाषा")
_SECTION_START = re.compile(r"^\s*[०-९0-9]+\.\s", re.MULTILINE)
_WORD = re.compile(r"[ऀ-ॣॱ-ॿ‌‍]+")


def _deletions(word: str) -> set[str]:
    return {word[:i] + word[i + 1 :] for i in range(len(word))}


def levenshtein_is_one(a: str, b: str) -> bool:
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b, strict=True)) == 1
    short, long_ = (a, b) if len(a) < len(b) else (b, a)
    return any(long_[:i] + long_[i + 1 :] == short for i in range(len(long_)))


class Lexicon:
    def __init__(self, words: Iterable[str]) -> None:
        self.words = frozenset(unicodedata.normalize("NFC", w) for w in words if w)
        self._by_deletion: defaultdict[str, set[str]] = defaultdict(set)
        for word in self.words:
            for variant in _deletions(word):
                self._by_deletion[variant].add(word)

    def __contains__(self, word: object) -> bool:
        return word in self.words

    def __len__(self) -> int:
        return len(self.words)

    def edit_distance_one(self, word: str) -> list[str]:
        """Lexicon entries at Levenshtein distance exactly 1 from ``word``."""
        deletions = _deletions(word)
        candidates = {d for d in deletions if d in self.words}  # word has one extra char
        candidates |= self._by_deletion.get(word, set())  # word is missing one char
        for variant in deletions:  # one char substituted
            candidates |= self._by_deletion.get(variant, set())
        return sorted(c for c in candidates if levenshtein_is_one(word, c))

    @classmethod
    def from_definitions(cls, texts: Iterable[str]) -> "Lexicon":
        words: set[str] = set()
        for text in texts:
            for section in definitions_sections(text):
                words.update(w for w in _WORD.findall(section) if any(map(is_devanagari, w)))
        return cls(words)

    def save(self, path: Path) -> None:
        path.write_text("\n".join(sorted(self.words)) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "Lexicon":
        return cls(path.read_text(encoding="utf-8").split())


def definitions_sections(text: str) -> list[str]:
    """The text of each definitions section: from a परिभाषा heading to the next section."""
    sections = []
    for match in _DEFINITIONS_HEADING.finditer(text):
        following = _SECTION_START.search(text, match.end())
        sections.append(text[match.start() : following.start() if following else len(text)])
    return sections
