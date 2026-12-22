import json

import pytest

from lecturenotes import llm, study
from lecturenotes.config import Settings
from lecturenotes.notes import NotesWriter
from lecturenotes.pipeline import run
from lecturenotes.progress import Silent
from lecturenotes.render import render_html

NOTES = """# Trees

*Made today*

## Overview

- About trees.

## Binary trees

### Key ideas

- Each node has at most two children.

### Code

```python
## this comment is not a heading
print(1)
```

### Practice problems

- PRACTICE

### Section summary

- Two children at most.

## Heaps

![Slide 1](assets/slide_001.png)

### Key ideas

- The parent is never smaller.

### Section summary

- Max at the top.

## Formula sheet

$$h = \\log_2 n$$

## Glossary

| Term | Meaning |
| --- | --- |
| Heap | A tree with order |

## Appendix: full transcript

SPOKEN
"""


class Scripted(llm.Backend):
    """Gives the prepared answers one after another."""
    name = label = "scripted"
    image_mode = "text"

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def available(self):
        return True, ""

    def generate(self, req):
        self.calls.append(req.prompt)
        return self.answers.pop(0)


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "notes.md").write_text(NOTES, encoding="utf-8")
    (tmp_path / "meta.json").write_text(json.dumps({"title": "Trees"}), encoding="utf-8")
    return tmp_path


def test_source_covers_every_topic_and_leaves_out_what_is_not_needed():
    src = study.source_text(NOTES, study.KINDS["summary"])
    assert "Each node has at most two children" in src and "The parent is never smaller" in src
    for word in ("PRACTICE", "SPOKEN", "slide_001"):
        assert word not in src
    # In a very long lecture the last topic still gets its share.
    long = "\n\n".join(f"## Topic {i}\n\n### Key ideas\n\n" + "word " * 5000 for i in range(20))
    src = study.source_text(long, study.KINDS["summary"], limit=20000)
    assert "## Topic 19" in src and len(src) < 21000


@pytest.mark.parametrize("kind", ["summary", "cheatsheet"])
def test_sheet_is_an_extra_file_and_notes_stay_the_same(folder, kind):
    res = study.make_sheet(folder, kind, Settings(), backend_override=llm.MockBackend())
    assert (folder / "notes.md").read_text(encoding="utf-8") == NOTES
    assert not (folder / "notes.html").exists()
    page = (folder / res["html"]).read_text(encoding="utf-8")
    assert res["html"] == f"{kind}.html" and f'data-sheet="{kind}"' in page
    assert ('<div class="cols">' in page) == (kind == "cheatsheet")
    assert "utilize" not in page
    assert res["max_pages"] == {"summary": 5, "cheatsheet": 3}[kind]


def test_too_long_answer_is_shortened_then_cut(folder):
    kind = study.KINDS["summary"]
    long = "\n\n".join(f"## Topic {i}\n\n" + "\n".join("- " + "word " * 20 for _ in range(40)) for i in range(8))
    short = "## Topic\n\n- Short now."
    ai = Scripted(long, short)
    study.make_sheet(folder, "summary", Settings(), backend_override=ai)
    assert "too long" in ai.calls[1]
    assert "Short now" in (folder / "summary.md").read_text(encoding="utf-8")

    study.make_sheet(folder, "summary", Settings(), backend_override=Scripted(long, long))
    text = (folder / "summary.md").read_text(encoding="utf-8")
    assert study.size(text) <= kind.limit + 60          # the title and date lines come on top
    assert all(f"## Topic {i}" in text for i in range(8))


def test_cut_keeps_blocks_whole():
    md = ("## A\n\n" + "\n".join(f"- point {i}" for i in range(30))
          + "\n\n$$\na = b\n$$\n\n| T | M |\n| --- | --- |\n| x | y |\n\n## B\n\n```python\n## note\nx = 1\n```")
    assert study.cut_to(md, 10000) == md
    for limit in range(30, study.size(md), 3):
        out = study.cut_to(md, limit)
        assert study.size(out) <= limit
        assert out.count("$$") % 2 == 0 and out.count("```") % 2 == 0
        assert not out.rstrip().endswith("| --- | --- |")


def test_without_ai_the_section_summaries_are_used(folder):
    s = Settings(backend="none")
    study.make_sheet(folder, "summary", s)
    text = (folder / "summary.md").read_text(encoding="utf-8")
    assert "Two children at most" in text and "Max at the top" in text and "without AI" in text
    study.make_sheet(folder, "cheatsheet", s)
    assert "log_2" in (folder / "cheatsheet.md").read_text(encoding="utf-8")

    (folder / "notes.md").write_text("# T\n\n## Part 1\n\n### What was said\n\nHello.", encoding="utf-8")
    with pytest.raises(study.CannotMake, match="needs an AI"):
        study.make_sheet(folder, "summary", s)


def test_sheet_command(folder, capsys):
    from lecturenotes.cli import main

    assert main(["sheet", str(folder), "cheatsheet", "--backend", "mock", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["html"] == "cheatsheet.html"
    assert main(["sheet", str(folder / "nothing"), "summary", "--backend", "mock", "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["type"] == "error"


def test_missing_section_summaries_are_added(tmp_path):
    ai = Scripted("## Heaps\n\n- Added for heaps.")
    writer = NotesWriter(llm.FallbackWriter([ai]), tmp_path, Settings(), Silent())
    text = "## Trees\n\n- a\n\n### Section summary\n\n- Kept.\n\n## Heaps\n\n- b"
    out = writer.add_missing_recaps(text)
    assert "## Trees" not in ai.calls[0].split("NOTES TO SUM UP")[0]
    assert out.count("### Section summary") == 2 and out.endswith("- Added for heaps.")
    # An AI that stops working leaves the notes as they were.
    writer = NotesWriter(llm.FallbackWriter([]), tmp_path, Settings(), Silent())
    assert writer.add_missing_recaps(text) == text


def test_notes_page_shows_each_section_summary_in_a_box(tmp_path):
    srt = tmp_path / "class.srt"
    srt.write_text("1\n00:00:01,000 --> 00:00:04,000\nProf: Trees have nodes.\n", encoding="utf-8")
    run([str(srt)], tmp_path / "out", Settings(), Silent(), backend_override=llm.MockBackend())
    page = (tmp_path / "out" / "notes.html").read_text(encoding="utf-8")
    box = page.split('<div class="recap">')[1].split("</div>")[0]
    assert "Section summary" in box and "Recap of part 1" in box

    render_html(NOTES, "Trees", tmp_path)
    page = (tmp_path / "notes.html").read_text(encoding="utf-8")
    assert page.count('<div class="recap">') == 2
    assert "Key ideas" not in "".join(p.split("</div>")[0] for p in page.split('<div class="recap">')[1:])
