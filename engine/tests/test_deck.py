import json
import re
import zipfile

import pytest
from PIL import Image
from pptx import Presentation

from lecturenotes import llm
from lecturenotes.config import Settings
from lecturenotes.deck import basic_slides, cut_notes, glossary_rows, make_deck, read_answer
from lecturenotes.mathpic import math_picture, plain, rich
from lecturenotes.pptx_deck import DeckBuilder, Rect, layers_of, route
from lecturenotes.progress import Silent

NOTES = """# Triangles

*Made on 22 December 2026, 1 slides*

## Overview

- Right triangles

## Right triangles

### Key ideas

- **Right angle:** One corner is 90 degrees.
- **Long side:** It is across from the right angle.

![Slide 1](assets/slide_001.png)

### Formulas and proofs

$$c^2 = a^2 + b^2$$

### Code

```python
## not a heading
print("hi")
```

### Questions from the lecture

**Student asked:** Why only right triangles?
**Teacher said:** The proof needs it.
**Fuller answer:** The squares only fit when the corner is 90 degrees.

## Glossary

| Term | Meaning |
| --- | --- |
| Leg | A short side |
| $|x|$ | Size of x |

## Appendix: full transcript

secret words
"""


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "assets").mkdir()
    Image.new("RGB", (640, 360), "white").save(tmp_path / "assets" / "slide_001.png")
    (tmp_path / "notes.md").write_text(NOTES, encoding="utf-8")
    (tmp_path / "meta.json").write_text(json.dumps({"title": "Triangles", "slides": 1, "duration": 60}))
    return tmp_path


def words(prs):
    return "\n".join(sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame)


def test_reads_slides_with_maths_code_and_a_cut_off_end(folder):
    got = read_answer(r"""Sure, here they are:
=== section
title: Angles
=== concept
title: **Main point.**
point: Head :: $\frac{a}{b}$ stays :: whole
image: assets/slide_001.png
say: First line
second line
=== concept
title: Bad picture
point: x :: y
image: assets/../../secret.png
=== code
title: Loop
```c
=== not a slide
std::cout << 1;
```
explain: lines 1-2 :: prints
=== compare
title: No rows
columns: A :: B
=== steps
title: Cut
step: Add :: 1+1""", folder)
    assert [s["type"] for s in got] == ["section", "concept", "concept", "code", "steps"]
    assert got[1]["title"] == "Main point" and got[1]["topic"] == "Angles"
    assert got[1]["points"] == [{"head": "Head", "text": r"$\frac{a}{b}$ stays :: whole"}]
    assert got[1]["image"] == "assets/slide_001.png" and got[1]["say"] == "First line\nsecond line"
    assert got[2]["image"] == ""
    assert got[3]["code"] == "=== not a slide\nstd::cout << 1;" and got[3]["explain"][0]["to"] == 2


def test_notes_are_cut_without_the_transcript(folder):
    parts, made, around = cut_notes(NOTES, 14000)
    assert len(parts) == 1 and "not a heading" in parts[0] and "secret words" not in parts[0]
    assert made == "22 December 2026"
    assert glossary_rows(around["glossary"]) == [("Leg", "A short side"), ("$|x|$", "Size of x")]
    long = "## Big\n\n" + "\n\n".join(f"### Sub {i}\n\n" + "word " * 100 for i in range(20))
    parts, _, _ = cut_notes(long, 2000)
    assert len(parts) > 3 and all(p.startswith("## Big") for p in parts)
    assert "".join(parts).count("### Sub") == 20


def test_deck_with_ai_has_animations_notes_and_meta(folder):
    r = make_deck(folder, Settings(), Silent(), llm.MockBackend())
    prs = Presentation(str(folder / "slides.pptx"))
    assert r["deck_slides"] == len(prs.slides) and r["deck_ai"] == ["test AI"]
    text = words(prs)
    assert "We use simple words." in text            # plain English pass
    assert "Words to know" in text and "secret words" not in text
    concept = next(s for s in prs.slides if s.shapes.title.text == "The main idea")
    assert "Start with the idea." in concept.notes_slide.notes_text_frame.text
    # Every animation points at a shape on its own slide.
    with zipfile.ZipFile(folder / "slides.pptx") as z:
        moving = 0
        for name in z.namelist():
            if re.fullmatch(r"ppt/slides/slide\d+\.xml", name):
                xml = z.read(name).decode()
                ids = set(re.findall(r'<p:cNvPr id="(\d+)"', xml))
                targets = set(re.findall(r'spid="(\d+)"', xml))
                assert targets <= ids
                moving += bool(targets)
    assert moving >= 4
    meta = json.loads((folder / "meta.json").read_text())
    assert meta["deck"] == "slides.pptx" and meta["slides"] == 1
    # Making them again keeps the last file, which may hold the user's own changes.
    make_deck(folder, Settings(), Silent(), llm.MockBackend())
    assert (folder / "slides_previous.pptx").exists()


def test_deck_without_ai_or_with_unreadable_ai(folder):
    class Chatty(llm.MockBackend):
        def generate(self, req):
            self.calls.append(req)
            return "I cannot do that."
    for backend, settings in ((None, Settings(backend="none")), (Chatty(), Settings())):
        r = make_deck(folder, settings, Silent(), backend)
        text = words(Presentation(str(folder / "slides.pptx")))
        assert r["deck_basic_parts"] == 1
        assert "One corner is 90 degrees." in text and "The squares only fit" in text and 'print("hi")' in text


def test_basic_notes_put_speech_under_the_slide_pictures(folder):
    got = basic_slides("## Part 1 (00:00 to 05:00)\n\n![Slide 1](assets/slide_001.png)\n\n### What was said\n\n"
                       "**Meeting:** Today we look at heat. Heat moves from hot to cold places.", folder)
    assert got[-1]["image"] and "Heat moves" in got[-1]["say"]


def test_everything_stays_on_the_slide_even_when_it_is_too_much(folder):
    long = "This sentence is here to fill the slide with many plain words again and again. "
    slides = [
        {"type": "concept", "points": [{"head": f"Point number {i}", "text": long * 3} for i in range(9)], "image": ""},
        {"type": "concept", "points": [{"head": "", "text": long} for _ in range(6)], "image": "assets/slide_001.png"},
        {"type": "steps", "problem": long * 2, "steps": [{"text": long, "math": r"\frac{a}{b}"} for _ in range(12)], "final": long},
        {"type": "compare", "columns": ["A", "B", "C"], "rows": [[f"r{i}", long, long] for i in range(12)]},
        {"type": "code", "code": "\n".join("x = 1  # " + "y" * (i * 4) for i in range(45)),
         "explain": [{"from": i, "to": i + 2, "text": long} for i in range(1, 45, 6)]},
        {"type": "formula", "math": r"\unknown{x} + " * 12 + "1", "text": long * 2,
         "symbols": [{"symbol": "x", "text": long} for _ in range(11)]},
        {"type": "question", "question": long * 3, "answer": long * 8},
        {"type": "words", "rows": [(f"Term {i}", long) for i in range(30)]},
    ]
    for n, loop in ((4, True), (8, True), (12, False)):
        nodes = [{"id": str(i), "label": f"Box {i} with a name", "note": long} for i in range(n)]
        edges = [{"a": str(i), "b": str(i + 1), "label": "then go on"} for i in range(n - 1)]
        slides.append({"type": "diagram", "nodes": nodes, "edges": edges + [{"a": str(n - 1), "b": "0", "label": "again"}] * loop})
    slides.append({"type": "diagram", "nodes": [{"id": str(i), "label": f"Leaf {i}", "note": ""} for i in range(9)],
                   "edges": [{"a": "0", "b": str(i), "label": ""} for i in range(1, 9)]})
    slides.append({"type": "diagram", "nodes": [{"id": str(i), "label": f"Item {i}", "note": "One line."} for i in range(12)],
                   "edges": [{"a": "0", "b": str(i), "label": ""} for i in range(1, 12)]})
    slides = [{"title": "A long title that says a lot " * 2, "topic": "Topic", "remember": long, "text": "", **s} for s in slides]
    out = folder / "big.pptx"
    count = DeckBuilder(folder).build(slides, "Big", out)
    prs = Presentation(str(out))
    assert count > len(slides)
    for i, s in enumerate(prs.slides, 1):
        for sh in s.shapes:
            assert sh.left >= 0 and sh.top >= 0, (i, sh.name)
            assert sh.left + sh.width <= prs.slide_width, (i, sh.name)
            assert sh.top + sh.height <= prs.slide_height, (i, sh.name)
    text = words(prs)
    assert all(f"Point number {i}" in text for i in range(9)) and "Term 29" in text


def test_arrows_go_around_boxes():
    assert layers_of(["a", "b", "c"], [("a", "b"), ("b", "c"), ("c", "a")]) == [["a"], ["b"], ["c"]]
    a, mid, b = Rect(0, 2, 1, 1), Rect(2, 2, 1, 1), Rect(4, 2, 1, 1)
    pts = route(a, b, [mid], Rect(0, 0, 6, 5), 0)
    assert max(y for _, y in pts) > 3 or min(y for _, y in pts) < 2


def test_long_steps_keep_counting_on_the_next_slide(folder):
    steps = [{"text": "Do this small thing and then say why it was done. " * 2, "math": ""} for _ in range(14)]
    out = folder / "steps.pptx"
    DeckBuilder(folder).build([{"type": "steps", "title": "Long", "problem": "", "steps": steps, "final": "Done"}], "x", out)
    numbers = [sh.text_frame.text for s in Presentation(str(out)).slides for sh in s.shapes if sh.name.startswith("Number")]
    assert numbers == [str(i) for i in range(1, 15)]


def test_maths_as_picture_and_as_text():
    pic = math_picture(r"\frac{-b \pm \sqrt{b^2-4ac}}{2a}")
    assert pic.png.startswith(b"\x89PNG") and pic.width > pic.height > 0
    assert math_picture(r"\frac{a") is None and math_picture(r"\nosuchthing{x}") is None
    assert plain(r"so $x^2 \le \frac{a+b}{2}$ costs \$5") == "so x^2 ≤ (a + b)/2 costs $5"
    assert plain("It costs $5 and $6 today") == "It costs $5 and $6 today"
    runs = rich("**bold** and `code` and $a_1$")
    assert runs[0].bold and any(r.code for r in runs) and runs[-1].level == -1


def test_the_users_own_questions_become_slides(folder):
    from lecturenotes.doubts import Answer, DoubtAnswerer, summary
    from lecturenotes.model import Doubt

    asked = [Answer(1, Doubt(12, "Why is a < b here?"), 0, "Right triangles", "no", "Because c is longest.\n\nMore detail."),
             Answer(2, Doubt(40, "Can c be zero?"), 0, "Right triangles")]
    block = "\n\n".join(DoubtAnswerer._block(None, a, []) for a in asked)
    notes = ("# Triangles\n\n" + "\n".join(summary(asked)) + "\n## Right triangles\n\n### Key ideas\n\n- One idea here.\n\n"
             "### Your questions answered\n\n" + block + "\n\n### Section summary\n\n- The recap.\n")
    parts, _, _ = cut_notes(notes, 14000)
    assert len(parts) == 1 and parts[0].startswith("## Right triangles") and "<a id" not in parts[0]
    got = basic_slides(parts[0], folder)
    own = [s for s in got if s["type"] == "question"]
    assert [(s["question"], s["answer"]) for s in own] == [("Why is a < b here?", "Because c is longest.")]
    assert own[0]["say"].startswith("Not covered in the lecture.") and "More detail." in own[0]["say"]
    assert got[-1]["title"] == "Section summary"
