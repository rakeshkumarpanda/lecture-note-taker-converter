"""Builds app/src/sample/notes.html, the page behind "See sample notes".

Run after changing app/src/sample/notes.md:  python scripts/build-sample.py
The page uses the KaTeX and Mermaid copies that are already inside the app.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "engine"))
from lecturenotes import render  # noqa: E402

SAMPLE = ROOT / "app" / "src" / "sample"
MODULES = "../../node_modules"


def slide() -> None:
    """The example slide: the list with its three markers."""
    im = Image.new("RGB", (1280, 720), "white")
    d = ImageDraw.Draw(im)

    def font(size):
        return ImageFont.load_default(size)
    d.rectangle((0, 0, 1280, 110), fill="#174ea6")
    d.text((60, 28), "Binary search: check the middle, drop half", fill="white", font=font(44))
    items = [4, 9, 15, 23, 42, 58, 71]
    for i, n in enumerate(items):
        x = 90 + i * 160
        d.rectangle((x, 280, x + 140, 410), fill="#fdd663" if i == 3 else "#e8f0fe", outline="#174ea6", width=4)
        d.text((x + 70, 345), str(n), fill="#202124", font=font(52), anchor="mm")
        d.text((x + 70, 440), str(i), fill="#5f6368", font=font(30), anchor="mm")
    for i, word in ((0, "low"), (3, "mid"), (6, "high")):
        x = 160 + i * 160
        d.text((x, 200), word, fill="#c5221f", font=font(38), anchor="mm")
        d.polygon([(x - 14, 235), (x + 14, 235), (x, 262)], fill="#c5221f")
    d.text((90, 540), "The list must be sorted.", fill="#202124", font=font(40))
    d.text((90, 600), "Middle too small: look right.  Middle too big: look left.", fill="#202124", font=font(40))
    (SAMPLE / "assets").mkdir(parents=True, exist_ok=True)
    im.save(SAMPLE / "assets" / "slide_001.png", optimize=True)


def page() -> None:
    render.CDN = {"katex_css": f"{MODULES}/katex/dist/katex.min.css", "katex_js": f"{MODULES}/katex/dist/katex.min.js",
                  "mermaid_js": f"{MODULES}/mermaid/dist/mermaid.min.js"}
    render.render_html((SAMPLE / "notes.md").read_text(encoding="utf-8"), "Sample notes: Binary search", SAMPLE)


if __name__ == "__main__":
    slide()
    page()
    print(f"Wrote {SAMPLE / 'notes.html'}")
