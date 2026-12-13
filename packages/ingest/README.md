# legal-ingest

PDF in, clean anchored text out: `ingest_pdf(...) -> NormalisedDocument`.

| Stage | Module | What it does |
|---|---|---|
| 1. Intake | `intake.py`, `storage.py` | SHA-256; write-once upload to MinIO with object lock (key `sha256/<hash>.pdf`); `source_document` row. A second copy of the same bytes raises `DuplicateDocumentError` naming the existing row. |
| 2. Extraction | `extract.py`, `ocr.py` | Per page: the pdfplumber text layer with one box per character. Only a page with no usable text layer goes to Tesseract (`nep`), which gives one box per word. Each page records `extraction_path`. |
| 3a. Detection | `detect.py`, `devanagari.py` | Font-map signatures (font name, or a high rate of known words after conversion) per font run. Statistics on Unicode text: invalid conjuncts, ZWJ/ZWNJ in impossible positions, orphaned matras. |
| 3b. Repair | `fontmaps/`, `repair.py` | Apply the detected map, move pre-base `ि` and reph to logical order, NFC. |
| 3c. Lexicon | `lexicon.py`, `correct.py` | Correct a token only with a unique lexicon entry at edit distance 1. Anything unverifiable is flagged and left as is. |
| 4. Numerals | `numerals.py` | `०-९` to `0-9` character by character. `text` and `surface_text` have the same length, so offsets are shared. |
| 5. Output | `models.py`, `pipeline.py` | `NormalisedPage`: text, surface text, offset-to-box map, encoding path, confidence, flagged spans, and every rewrite with the rule that justifies it. |

Every character carries the set of source glyphs it came from (`anchored.py`),
through every repair step. That is how any offset in the output resolves to a
box on its page.

## Rules worth knowing

- **Nothing is rewritten without a rule.** A changed token is covered either by
  a `font_map` rewrite or by a `lexicon_ed1` rewrite, and both are listed in
  `NormalisedPage.rewrites`. Suspicious Unicode with no matching font map is
  flagged, never reordered.
- **Lexicon correction needs evidence of damage.** The token must also have a
  structural anomaly, come from a low-confidence OCR word, or sit on a page
  detected as `unicode_suspect`. Absence from the lexicon is not enough: Nepali
  inflections are one edit apart (`गर्न` / `गर्ने` / `गर्नु`), and applying the
  rule to every out-of-lexicon word rewrote 27 correct words on the Preeti
  fixture.
- **Font maps.** Preeti is mapped and checked against a real document: the NRB
  unified directive 2081 (298 pages, mostly Preeti). After the fixes it
  prompted (the `m` hook glyph that completes प/भ/उ/त्र to its left, a full
  letter built from a half form plus the ा-bar, signs typed twice on top of each
  other, `:` typed with the visarga key, and the glyphs marked "confirmed" in
  `fontmaps/preeti.py`), 5 unmapped glyphs remain in the document, each
  flagged. **Bishall** is Preeti with the number row's two levels swapped
  (checked on the same document). **Fontasy Himali** is mapped only for digits
  and punctuation, which is all that document uses it for. Kantipur is matched
  by name on the assumption that it shares Preeti's layout; that is unchecked.
  Unknown glyphs are flagged (`unmapped_legacy_glyph`), not guessed.
- **Known legacy fonts without a map** (Sagarmatha, Himalb, PCS Nepali, ...)
  are not passed through as if they were text. Every token in them is flagged
  `unsupported_legacy_font`; the encoding path reads
  `legacy:unsupported:<font>`; page confidence counts those characters as
  unread.
- **OCR numerals.** A wordlist cannot verify a number. OCR numerals below the
  confidence floor are flagged, but Tesseract can misread `५` as `४` with high
  confidence. Numbers from scanned pages need human review.

## Fixtures

`tests/fixtures/` holds a synthetic corpus of 20 pages: a clean Unicode act, a
Preeti act, a scanned act and a mixed-numeral notice. Each comes with gold
transcripts and the drawn box of every gold word. The gold is the source text
the PDFs are rendered from, so it is exact by construction. It is not a
transcript of a real government PDF. Rebuild with `make fixtures`; sources are
in `tests/fixtures/source/`. Add real documents and their gold as further
`pdf/` + `gold/` pairs.

`normalise_pdf(..., pages={4, 5, 6})` processes only the listed (1-based)
pages, for work on part of a large document.

OCR needs the `tesseract` binary on `PATH` and the pinned model:
`make ocr-data` (run by `make up`) downloads it into `.tessdata/`.
