"""Gold-annotated fixture corpora: PDFs plus gold transcripts.

A corpus directory holds ``pdf/<name>.pdf`` and ``gold/<name>.json``. A gold
document has a ``category`` and per page the gold ``text`` and the ``words``
with the boxes they were drawn in.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class GoldDocument:
    name: str
    category: str
    pdf: bytes
    data: dict[str, Any]

    @property
    def pages(self) -> list[dict[str, Any]]:
        pages: list[dict[str, Any]] = self.data["pages"]
        return pages


def load_corpus(directory: Path) -> list[GoldDocument]:
    docs = []
    for gold_path in sorted((directory / "gold").glob("*.json")):
        data = json.loads(gold_path.read_text(encoding="utf-8"))
        pdf = (directory / "pdf" / f"{data['name']}.pdf").read_bytes()
        docs.append(GoldDocument(data["name"], data["category"], pdf, data))
    return docs
