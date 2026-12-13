"""What an instrument calls its provisions, in Nepali and English.

An Act's section is a दफा; a Nepal Rastra Bank directive's is a बुँदा. The
grammar is the same; the words in citation labels and cross-references are not.
"""

from dataclasses import dataclass, field
from typing import Literal


@dataclass(frozen=True)
class Profile:
    name: Literal["act", "directive"]
    words_ne: dict[str, str]
    words_en: dict[str, str]
    reference_words: dict[str, str] = field(default_factory=dict)
    """Word in running text → the node kind it cites."""


_COMMON_NE = {
    "part": "भाग",
    "chapter": "परिच्छेद",
    "clause": "खण्ड",
    "subclause": "उपखण्ड",
    "schedule": "अनुसूची",
}
_COMMON_EN = {
    "part": "Part",
    "chapter": "Chapter",
    "schedule": "Schedule",
}
_COMMON_REFERENCES = {
    "परिच्छेद": "chapter",
    "खण्ड": "clause",
    "उपखण्ड": "subclause",
    "अनुसूची": "schedule",
    "chapter": "chapter",
    "part": "part",
    "section": "section",
    "subsection": "subsection",
    "sub-section": "subsection",
    "clause": "clause",
    "sub-clause": "subclause",
    "subclause": "subclause",
    "schedule": "schedule",
}

ACT = Profile(
    name="act",
    words_ne={**_COMMON_NE, "section": "दफा", "subsection": "उपदफा"},
    words_en={**_COMMON_EN, "section": "Section"},
    reference_words={**_COMMON_REFERENCES, "दफा": "section", "उपदफा": "subsection"},
)

DIRECTIVE = Profile(
    name="directive",
    words_ne={**_COMMON_NE, "section": "बुँदा", "subsection": "उपबुँदा"},
    words_en={**_COMMON_EN, "section": "Point"},
    reference_words={
        **_COMMON_REFERENCES,
        "बुँदा": "section",
        "बूँदा": "section",
        "बुदा": "section",
        "उपबुँदा": "subsection",
        "उपबूँदा": "subsection",
        "उपबुदा": "subsection",
        "खण्ड": "clause",
    },
)
