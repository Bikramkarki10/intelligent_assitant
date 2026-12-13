"""Stage 4: Devanagari digits to ASCII, character by character.

Documents mix numeral systems inside one reference ("दफा 1२", "दफा ७ को
उपदफा (3)"), so each digit is mapped on its own and nothing assumes a page or
a reference uses one system. Every other character is untouched, so the
normalised text has exactly the same length and offsets as the surface text.
"""

DEVANAGARI_TO_ASCII = str.maketrans("०१२३४५६७८९", "0123456789")


def normalise_digits(text: str) -> str:
    return text.translate(DEVANAGARI_TO_ASCII)
