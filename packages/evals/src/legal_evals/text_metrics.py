"""Text agreement metrics against gold transcripts."""

import re
import unicodedata

TOKEN = re.compile(r"[^\s।॥,;:()“”\"'‘’–—\-.?!]+|[।॥]")


def tokens(text: str) -> list[str]:
    """Words and dandas, NFC; other punctuation and whitespace are separators."""
    return TOKEN.findall(unicodedata.normalize("NFC", text))


def token_edit_distance(predicted: list[str], gold: list[str]) -> int:
    previous = list(range(len(gold) + 1))
    for i, p in enumerate(predicted, 1):
        current = [i]
        for j, g in enumerate(gold, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (p != g)))
        previous = current
    return previous[-1]


def token_agreement(predicted: str, gold: str) -> tuple[int, int]:
    """(token errors, gold tokens): agreement is ``1 - errors / gold tokens``."""
    gold_tokens = tokens(gold)
    return token_edit_distance(tokens(predicted), gold_tokens), len(gold_tokens)
