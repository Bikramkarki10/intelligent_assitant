"""Build the synthetic fixture corpus: PDFs plus gold transcripts.

    uv run python packages/ingest/tests/fixtures/build_fixtures.py

Gold text is the source text the PDFs are rendered from, so it is exact by
construction. Every gold word's drawn box is recorded so tests can check that
offsets in repaired text land on the right part of the right page.

* clean Unicode: Noto Sans Devanagari, unshaped, so the text layer is in
  logical order (as a correctly tagged PDF would extract);
* legacy Preeti: the text is encoded to Preeti key codes and drawn with a font
  whose name is "Preeti", the way Preeti-typeset PDFs store text; some numbers
  are drawn in a second, Latin font;
* scanned: the act is shaped with HarfBuzz (Pillow + raqm) into a 300 dpi image,
  blurred slightly and placed in a PDF with no text layer;
* mixed numerals: a clean Unicode notice whose references mix ० and 0 digits.

Markup in the source texts:
``[[surface|gold]]`` draws ``surface`` (``raw:`` = literal Preeti codes,
otherwise Unicode to be encoded) where the gold transcript has ``gold``;
``<<text>>`` draws ``text`` in the Latin font.
"""

import io
import json
import re
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fontTools.ttLib import TTFont
from fpdf import FPDF
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
FONTS = HERE / "fonts"
SOURCE = HERE / "source"
PDF_DIR = HERE / "pdf"
GOLD_DIR = HERE / "gold"

PAGE_BREAK = "=== PAGE ==="
MARGIN_X, FIRST_BASELINE, LINE_HEIGHT = 50.0, 80.0, 28.0
SIZE = 13.0
DPI = 300
CREATED = datetime(2026, 1, 1, tzinfo=UTC)
MARKUP = re.compile(r"\[\[(?P<surface>[^|\]]+)\|(?P<gold>[^\]]+)\]\]|<<(?P<latin>[^>]+)>>")

# ----------------------------------------------------------- Preeti encoder

_CONS_FULL = {
    "ब": "a",
    "द": "b",
    "म": "d",
    "भ": "e",
    "न": "g",
    "ज": "h",
    "व": "j",
    "प": "k",
    "ल": "n",
    "य": "o",
    "च": "r",
    "क": "s",
    "त": "t",
    "ग": "u",
    "ख": "v",
    "ध": "w",
    "ह": "x",
    "थ": "y",
    "श": "z",
    "स": ";",
    "र": "/",
    "घ": "3",
    "छ": "5",
    "ट": "6",
    "ठ": "7",
    "ड": "8",
    "ढ": "9",
    "ञ": "`",
    "ङ": "ª",
    "ण": "0f",
    "फ": "km",
    "झ": "em",
    "ष": "if",
}
_CONS_HALF = {
    "ब": "A",
    "म": "D",
    "भ": "E",
    "न": "G",
    "ज": "H",
    "व": "J",
    "प": "K",
    "ल": "N",
    "त": "T",
    "च": "R",
    "क": "S",
    "ग": "U",
    "ख": "V",
    "ध": "W",
    "ह": "X",
    "थ": "Y",
    "श": "Z",
    "ष": "i",
    "स": ":",
    "ञ": "~",
    "ण": "0",
}
_CONJUNCTS = {  # (cluster, is_half) -> code; longest first
    "क्ष्": "I",
    "क्ष": "If",
    "त्र": "q",
    "ज्ञ": "1",
    "श्र": ">",
    "द्द": "2",
    "द्ध": "4",
    "त्त": "Q",
    "द्य": "B",
    "क्र": "qm",
    "क्त": "Qm",
}
_MATRAS = {"ा": "f", "ी": "L", "ु": "'", "ू": '"', "ृ": "[", "े": "]", "ै": "}", "ो": "f]", "ौ": "f}"}
_MODS = {"ं": "+", "ँ": "F", "ः": "M"}
_VOWELS = {
    "अ": "c",
    "आ": "cf",
    "इ": "O",
    "ई": "O{",
    "उ": "p",
    "ऊ": "pm",
    "ए": "P",
    "ऐ": "P]",
    "ओ": "cf]",
    "औ": "cf}",
    "ऋ": "C",
}
_OTHER = {"।": ".", ",": ",", "(": "-", ")": "_", "?": "<", ".": "=", " ": " "}
_DIGITS = dict(zip("०१२३४५६७८९", ")!@#$%^&*(", strict=True))
VIRAMA = "्"


def _is_cons(c: str) -> bool:
    return "क" <= c <= "ह"


def _encode_cluster(cluster: str) -> str:
    out, i = "", 0
    while i < len(cluster):
        for key in sorted(_CONJUNCTS, key=len, reverse=True):
            if cluster.startswith(key, i) and not (
                not key.endswith(VIRAMA)
                and cluster.startswith(VIRAMA, i + len(key))
                and key + VIRAMA in _CONJUNCTS
            ):
                out += _CONJUNCTS[key]
                i += len(key)
                break
        else:
            c = cluster[i]
            if cluster[i + 1 : i + 3] == VIRAMA + "र":  # rakar: full letter + subscript ra
                out += _CONS_FULL[c] + ("«" if c in "टठडढ" else "|")
                i += 3
                continue
            half = cluster[i + 1 : i + 2] == VIRAMA
            if half:
                out += _CONS_HALF.get(c) or _CONS_FULL[c] + "\\"
                i += 2
            else:
                out += _CONS_FULL[c]
                i += 1
    return out


def encode_preeti(word: str) -> str:
    out, i = "", 0
    while i < len(word):
        c = word[i]
        if c in _VOWELS:
            j = i + 1
            mods = ""
            while j < len(word) and word[j] in _MODS:
                mods += _MODS[word[j]]
                j += 1
            out += _VOWELS[c] + mods
            i = j
            continue
        if c in _DIGITS or c in _OTHER:
            out += _DIGITS.get(c) or _OTHER[c]
            i += 1
            continue
        if not _is_cons(c):
            raise ValueError(f"cannot encode {c!r} in {word!r}")
        reph = c == "र" and word[i + 1 : i + 2] == VIRAMA and _is_cons(word[i + 2 : i + 3] or "x")
        if reph:
            i += 2
        j = i + 1
        while j + 1 < len(word) and word[j] == VIRAMA and _is_cons(word[j + 1]):
            j += 2
        if j < len(word) and word[j] == VIRAMA:
            j += 1  # word-final half form
        cluster = word[i:j]
        matras = ""
        while j < len(word) and (word[j] in _MATRAS or word[j] == "ि"):
            matras += word[j]
            j += 1
        mods = ""
        while j < len(word) and word[j] in _MODS:
            mods += _MODS[word[j]]
            j += 1
        if cluster == "र" and matras in ("ु", "ू"):
            body = "?" if matras == "ु" else "¿"
            matras = ""
        else:
            body = _encode_cluster(cluster)
        pre = "l" if "ि" in matras else ""
        out += pre + body + "".join(_MATRAS[m] for m in matras if m != "ि") + mods
        out += "{" if reph else ""
        i = j
    return out


KNOWN_PREETI = {  # real-world Preeti spellings: the encoder must agree with them
    "नेपाल राष्ट्र बैंक": "g]kfn /fi6« a}+s",
    "को": "sf]",
    "गर्ने": "ug]{",
    "विधि": "ljlw",
    "ऐन": "P]g",
    "आयोग": "cfof]u",
    "दफा": "bkmf",
    "सरकार": ";/sf/",
    "कार्यकारी": "sfo{sf/L",
    "राष्ट्रिय": "/fli6«o",
    "मन्त्रालय": "dGqfno",
    "जिल्ला": "lhNnf",
    "प्रदेश": "k|b]z",
    "निर्देशन": "lgb]{zg",
    "कारण": "sf/0f",
}

# ------------------------------------------------------------------- layout


def parse(path: Path) -> list[list[str]]:
    pages = path.read_text(encoding="utf-8").split(PAGE_BREAK)
    return [list(page.strip("\n").split("\n")) for page in pages]


def gold_line(line: str) -> str:
    return MARKUP.sub(lambda m: m["gold"] or m["latin"], line)


def preeti_font(tmp: Path) -> Path:
    font = TTFont(FONTS / "NotoSans-Regular.ttf")
    for record in font["name"].names:
        if record.nameID in (1, 4, 6, 16):
            record.string = "Preeti"
    path = tmp / "Preeti.ttf"
    font.save(path)
    return path


def new_pdf() -> FPDF:
    pdf = FPDF(unit="pt", format="A4")
    pdf.set_creation_date(CREATED)
    pdf.set_auto_page_break(False)
    pdf.add_font("deva", fname=str(FONTS / "NotoSansDevanagari-Regular.ttf"))
    pdf.add_font("latin", fname=str(FONTS / "NotoSans-Regular.ttf"))
    return pdf


def word_box(x: float, width: float, baseline: float) -> list[float]:
    return [
        round(x, 2),
        round(baseline - 0.95 * SIZE, 2),
        round(x + width, 2),
        round(baseline + 0.4 * SIZE, 2),
    ]


def draw_segments(pdf: FPDF, x: float, y: float, segments: list[tuple[str, str]]) -> float:
    for font, text in segments:
        pdf.set_font(font, size=SIZE)
        pdf.text(x, y, text)
        x += pdf.get_string_width(text)
    return x


def layout(
    pdf: FPDF, pages: list[list[str]], segments_of: Callable[[str], list[tuple[str, str]]]
) -> list[dict[str, Any]]:
    gold_pages = []
    for lines in pages:
        pdf.add_page()
        words = []
        for n, line in enumerate(lines):
            baseline = FIRST_BASELINE + n * LINE_HEIGHT
            x = MARGIN_X
            for k, word in enumerate(_split_words(line)):
                if k:
                    pdf.set_font("deva", size=SIZE)
                    x += pdf.get_string_width(" ")
                end = draw_segments(pdf, x, baseline, segments_of(word))
                words.append(
                    {"text": gold_line(word), "bbox": word_box(x, end - x, baseline), "line": n}
                )
                x = end
            if x > 595 - MARGIN_X:
                raise ValueError(f"line too wide ({x:.0f}pt): {line}")
        gold_pages.append({"text": "\n".join(gold_line(ln) for ln in lines), "words": words})
    return gold_pages


def _split_words(line: str) -> list[str]:
    protected = MARKUP.sub(lambda m: m.group().replace(" ", "\0"), line)
    return [w.replace("\0", " ") for w in protected.split(" ") if w]


def unicode_segments(word: str) -> list[tuple[str, str]]:
    return [("deva", gold_line(word))]


def preeti_segments(word: str) -> list[tuple[str, str]]:
    segments: list[tuple[str, str]] = []
    pos = 0
    for m in MARKUP.finditer(word):
        if m.start() > pos:
            segments.append(("preeti", encode_preeti(word[pos : m.start()])))
        if m["latin"]:
            segments.append(("latin", m["latin"]))
        else:
            surface = m["surface"]
            raw = surface[4:] if surface.startswith("raw:") else encode_preeti(surface)
            segments.append(("preeti", raw))
        pos = m.end()
    if pos < len(word):
        segments.append(("preeti", encode_preeti(word[pos:])))
    return segments


# ------------------------------------------------------------------- builds


def build_unicode(name: str, category: str) -> dict[str, Any]:
    pdf = new_pdf()
    gold = layout(pdf, parse(SOURCE / f"{name}.txt"), unicode_segments)
    pdf.output(str(PDF_DIR / f"{name}.pdf"))
    return {"name": name, "category": category, "pages": gold}


def build_preeti(name: str, tmp: Path) -> dict[str, Any]:
    for unicode_text, preeti in KNOWN_PREETI.items():
        encoded = " ".join(encode_preeti(w) for w in unicode_text.split())
        assert encoded == preeti, (unicode_text, encoded, preeti)
    pdf = new_pdf()
    pdf.add_font("preeti", fname=str(preeti_font(tmp)))
    gold = layout(pdf, parse(SOURCE / f"{name}.txt"), preeti_segments)
    pdf.output(str(PDF_DIR / f"{name}.pdf"))
    return {"name": name, "category": "legacy_font", "pages": gold}


def build_scanned(name: str) -> dict[str, Any]:
    pages = parse(SOURCE / f"{name}.txt")
    gold = layout(new_pdf(), pages, unicode_segments)  # word boxes: line bands are what count
    # Pillow + raqm (HarfBuzz) shapes Devanagari correctly; fpdf2's shaping put
    # ि after the wrong consonant and drew visible halants instead of conjuncts.
    scale = DPI / 72
    font = ImageFont.truetype(
        str(FONTS / "NotoSansDevanagari-Regular.ttf"),
        round(SIZE * scale),
        layout_engine=ImageFont.Layout.RAQM,
    )
    scan = FPDF(unit="pt", format="A4")
    scan.set_creation_date(CREATED)
    for lines in pages:
        image = Image.new("L", (round(scan.w * scale), round(scan.h * scale)), 255)
        draw = ImageDraw.Draw(image)
        for n, line in enumerate(lines):
            baseline = (FIRST_BASELINE + n * LINE_HEIGHT) * scale
            draw.text(
                (MARGIN_X * scale, baseline),
                gold_line(line),
                font=font,
                fill=0,
                anchor="ls",
                language="ne",
            )
        image = image.filter(ImageFilter.GaussianBlur(0.7))
        buffer = io.BytesIO()
        image.save(buffer, format="PNG", optimize=True)
        scan.add_page()
        scan.image(buffer, x=0, y=0, w=scan.w, h=scan.h)
    scan.output(str(PDF_DIR / f"{name}.pdf"))
    return {"name": name, "category": "scanned", "pages": gold}


REFERENCES = [  # surface form in the PDF -> expected normalised form
    ("दफा 1२", "दफा 12"),
    ("उपदफा (२)", "उपदफा (2)"),
    ("दफा ७", "दफा 7"),
    ("उपदफा (3)", "उपदफा (3)"),
    ("नियम 2०", "नियम 20"),
    ("अनुसूची-१", "अनुसूची-1"),
    ("दफा 15", "दफा 15"),
    ("दफा ३४", "दफा 34"),
    ("उपदफा (1)", "उपदफा (1)"),
    ("दफा 4५", "दफा 45"),
    ("दफा ४6", "दफा 46"),
    ("नियम १०2", "नियम 102"),
    ("उपनियम (३)", "उपनियम (3)"),
    ("2081।0४।1५", "2081।04।15"),
    ("दफा २१ (क)", "दफा 21 (क)"),
    ("दफा 21क", "दफा 21क"),
    ("दफा ९9", "दफा 99"),
    ("१२० दिन", "120 दिन"),
    ("भाग 3", "भाग 3"),
    ("उपदफा (१२)", "उपदफा (12)"),
    ("उपदफा (13)", "उपदफा (13)"),
    ("(१४)", "(14)"),
    ("(15)", "(15)"),
]


def main() -> None:
    PDF_DIR.mkdir(exist_ok=True)
    GOLD_DIR.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        docs = [
            build_unicode("act_a_clean", "clean_unicode"),
            build_preeti("act_b_preeti", Path(tmp)),
            build_scanned("act_c_scanned"),
            build_unicode("notice_mixed_numerals", "mixed_numerals"),
        ]
    docs[3]["references"] = [{"surface": s, "normalised": n} for s, n in REFERENCES]
    for doc in docs:
        (GOLD_DIR / f"{doc['name']}.json").write_text(
            json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )
    total = sum(len(d["pages"]) for d in docs)
    print(f"built {len(docs)} documents, {total} pages")


if __name__ == "__main__":
    main()
