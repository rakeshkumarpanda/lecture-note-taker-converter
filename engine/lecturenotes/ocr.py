"""Read the words on slide images with Tesseract, when it is installed."""
from __future__ import annotations

import shutil
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def ocr_available() -> bool:
    if not shutil.which("tesseract"):
        return False
    try:
        import pytesseract  # noqa: F401
        return True
    except Exception:
        return False


def read_text(image: str | Path) -> str:
    if not ocr_available():
        return ""
    try:
        import pytesseract
        from PIL import Image
        with Image.open(image) as im:
            text = pytesseract.image_to_string(im)
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        return "\n".join(lines)
    except Exception:
        return ""
