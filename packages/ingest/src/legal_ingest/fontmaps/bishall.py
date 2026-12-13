"""Bishall: the Preeti layout with the number row's two levels swapped.

Checked on real text (NRB unified directive, 2081, page 201): numbered rows
are typed with plain digits (``1= gub df}Hbft`` = १. नगद मौज्दात) and the
shifted keys carry letters (``k|lta$tf`` = प्रतिबद्धता, ``qm]l*^;{`` =
क्रेडिटर्स, ``C)fkq`` = ऋणपत्र).
"""

from legal_ingest.fontmaps.base import FontMap
from legal_ingest.fontmaps.preeti import PREETI

_SWAP = dict(zip("1234567890", "!@#$%^&*()", strict=True))
_SWAP.update({v: k for k, v in _SWAP.items()})

BISHALL = FontMap(
    family="bishall",
    font_name_signatures=("bishall",),
    glyphs={_SWAP.get(k, k) if len(k) == 1 else k: v for k, v in PREETI.glyphs.items()},
    common_words=PREETI.common_words,
)
