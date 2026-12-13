"""Preeti (and Kantipur, which shares its layout) to Unicode.

The table follows the Preeti typewriter layout as used by widely deployed
Preeti-to-Unicode converters. Extended Latin-1 glyphs are included only where
the mapping is well attested; anything else is reported as unmapped and the
token is flagged rather than guessed.

Checked against a real Preeti document (the NRB unified directive, 2081);
glyphs confirmed there are marked. Kantipur is assumed to share the layout and
has not been checked against a real Kantipur document.
"""

from legal_ingest.fontmaps.base import HOOK, PRE_BASE_I, REPH_MARK, FontMap

_SINGLE: dict[str, str] = {
    # lower case
    "a": "ब",
    "b": "द",
    "c": "अ",
    "d": "म",
    "e": "भ",
    "f": "ा",
    "g": "न",
    "h": "ज",
    "i": "ष्",
    "j": "व",
    "k": "प",
    "l": PRE_BASE_I,
    "m": HOOK,  # completes प/भ/उ/प्/त्र/त्त to its left: see base._attach_hooks
    "n": "ल",
    "o": "य",
    "p": "उ",
    "q": "त्र",
    "r": "च",
    "s": "क",
    "t": "त",
    "u": "ग",
    "v": "ख",
    "w": "ध",
    "x": "ह",
    "y": "थ",
    "z": "श",
    # upper case: mostly half forms
    "A": "ब्",
    "B": "द्य",
    "C": "ऋ",
    "D": "म्",
    "E": "भ्",
    "F": "ँ",
    "G": "न्",
    "H": "ज्",
    "I": "क्ष्",
    "J": "व्",
    "K": "प्",
    "L": "ी",
    "M": "ः",
    "N": "ल्",
    "O": "इ",
    "P": "ए",
    "Q": "त्त",
    "R": "च्",
    "S": "क्",
    "T": "त्",
    "U": "ग्",
    "V": "ख्",
    "W": "ध्",
    "X": "ह्",
    "Y": "थ्",
    "Z": "श्",
    # number row: letters unshifted, digits shifted
    "1": "ज्ञ",
    "2": "द्द",
    "3": "घ",
    "4": "द्ध",
    "5": "छ",
    "6": "ट",
    "7": "ठ",
    "8": "ड",
    "9": "ढ",
    "0": "ण्",
    "!": "१",
    "@": "२",
    "#": "३",
    "$": "४",
    "%": "५",
    "^": "६",
    "&": "७",
    "*": "८",
    "(": "९",
    ")": "०",
    # punctuation keys
    "-": "(",
    "_": ")",
    "+": "ं",
    "[": "ृ",
    "{": REPH_MARK,
    "]": "े",
    "}": "ै",
    "\\": "्",
    "|": "्र",
    ";": "स",
    ":": "स्",
    "'": "ु",
    '"': "ू",
    ",": ",",
    "<": "?",
    ".": "।",
    ">": "श्र",
    "/": "र",
    "?": "रु",
    "=": ".",
    "`": "ञ",
    "~": "ञ्",
    # well-attested Latin-1 extensions
    "«": "्र",
    "¿": "रू",
    "ª": "ङ",
    "Ø": "्य",
    # confirmed on real text (NRB unified directive, 2081): आˆनो = आफ्नो,
    # लेखाÍन = लेखाङ्कन, बैंकिË = बैंकिङ्ग, र÷वा = र/वा, छु§ै = छुट्टै,
    # पु¥याएको = पुर्‍याएको, संस्थाåारा = संस्थाद्वारा, æघÆ = “घ”, ± = +
    "ˆ": "फ्",
    "Í": "ङ्क",
    "Ë": "ङ्ग",
    "÷": "/",
    "§": "ट्ट",
    "¥": "र्‍",
    "å": "द्व",
    "æ": "“",
    "Æ": "”",
    "±": "+",
    "Ö": "=",  # पुँजी अनुपात Ö (a formula)
    "Ü": "%",  # कुल सम्पत्तिको २Ü
    "£": "घ्",  # सीमा ना£ने = नाघ्ने
    "¶": "ठ्ठ",  # झु¶ा = झुट्ठा
    "…": "‘",  # …घÚ = ‘घ’
    "Ú": "’",
}

_MULTI: dict[str, str] = {
    # the hook glyph `m` completes a preceding glyph
    # a half form plus the ा-bar is the full letter
    "0f": "ण",
    "If": "क्ष",
    "if": "ष",
    # vowels built from several glyphs
    "cf": "आ",
    "cf]": "ओ",
    "cf}": "औ",
    "P]": "ऐ",
    "O{": "ई",
    # ो/ौ are ा-bar plus a top sign, typed in either order
    "f]": "ो",
    "]f": "ो",
    "f}": "ौ",
    "}f": "ौ",
}

PREETI = FontMap(
    family="preeti",
    font_name_signatures=("preeti", "kantipur"),
    glyphs={**_SINGLE, **_MULTI},
    common_words=frozenset(
        [
            "को",
            "का",
            "की",
            "र",
            "मा",
            "छ",
            "छन्",
            "हुने",
            "गर्ने",
            "गरी",
            "वा",
            "यस",
            "ऐन",
            "दफा",
            "नेपाल",
            "सरकार",
            "बमोजिम",
            "लागि",
            "भएको",
            "सक्ने",
            "पनि",
            "त्यस्तो",
            "गर्नु",
            "सम्बन्धी",
            "प्रदेश",
            "जिल्ला",
            "समिति",
            "अधिकारी",
        ]
    ),
)
