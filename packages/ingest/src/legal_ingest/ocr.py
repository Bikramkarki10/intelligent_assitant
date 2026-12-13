"""Tesseract OCR with word-level boxes (TSV output)."""

import csv
import io
import os
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL.Image import Image

from legal_ingest.settings import IngestSettings


class OcrError(RuntimeError):
    pass


@dataclass(frozen=True)
class OcrWord:
    text: str
    left: int
    top: int
    width: int
    height: int
    confidence: float  # 0..1
    line_key: tuple[int, int, int]  # (block, paragraph, line)


class TesseractOcr:
    """Runs the ``tesseract`` CLI. Needs the ``nep`` model (see ``make ocr-data``)."""

    def __init__(self, settings: IngestSettings) -> None:
        self._settings = settings

    def words(self, image: Image) -> list[OcrWord]:
        env = dict(os.environ)
        if self._settings.tessdata_dir is not None:
            env["TESSDATA_PREFIX"] = str(self._settings.tessdata_dir)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "page.png"
            image.save(path)
            try:
                result = subprocess.run(  # noqa: S603 - fixed argv, no shell
                    [
                        self._settings.tesseract_cmd,
                        str(path),
                        "stdout",
                        "-l",
                        self._settings.ocr_language,
                        "--psm",
                        "4",
                        # not the `tsv` config file: tessdata_dir may hold only models
                        "-c",
                        "tessedit_create_tsv=1",
                    ],
                    capture_output=True,
                    env=env,
                    check=True,
                )
            except FileNotFoundError as exc:
                raise OcrError(f"tesseract not found: {self._settings.tesseract_cmd}") from exc
            except subprocess.CalledProcessError as exc:
                raise OcrError(exc.stderr.decode("utf-8", "replace")) from exc
        return _parse_tsv(result.stdout.decode("utf-8"))


def _parse_tsv(tsv: str) -> list[OcrWord]:
    words: list[OcrWord] = []
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        if row["level"] != "5" or not text:
            continue
        words.append(
            OcrWord(
                text=text,
                left=int(row["left"]),
                top=int(row["top"]),
                width=int(row["width"]),
                height=int(row["height"]),
                confidence=max(float(row["conf"]), 0.0) / 100,
                line_key=(int(row["block_num"]), int(row["par_num"]), int(row["line_num"])),
            )
        )
    return words
