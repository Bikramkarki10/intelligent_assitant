"""Download the pinned Tesseract Nepali model into .tessdata/ and verify its hash.

uv run python scripts/fetch_ocr_model.py
"""

import hashlib
import sys
import urllib.request
from pathlib import Path

URL = "https://github.com/tesseract-ocr/tessdata_best/raw/4.1.0/nep.traineddata"
SHA256 = "54907633d05bb9fae7dbfb3d8a61ddf2f579127375aa53b8afc657efb34a79f0"
TARGET = Path(__file__).resolve().parents[1] / ".tessdata" / "nep.traineddata"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    if TARGET.exists() and sha256(TARGET) == SHA256:
        print(f"{TARGET} is present and verified")
        return 0
    TARGET.parent.mkdir(exist_ok=True)
    partial = TARGET.with_suffix(".part")
    with urllib.request.urlopen(URL) as response:
        partial.write_bytes(response.read())
    if sha256(partial) != SHA256:
        partial.unlink()
        print(f"hash mismatch for {URL}", file=sys.stderr)
        return 1
    partial.replace(TARGET)
    print(f"downloaded {TARGET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
