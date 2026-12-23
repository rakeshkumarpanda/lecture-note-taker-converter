"""One guide, one formula sheet and one mixed test for a whole course."""
import json

import pytest

from lecturenotes import course, llm
from lecturenotes.cli import main
from lecturenotes.config import Settings
from lecturenotes.progress import Silent


def notes(root, name, topics, formulas="", quiz=0):
    folder = root / name
    folder.mkdir(parents=True)
    body = "".join(f"## {t}\n\nLong text about {t}.\n\n### Section summary\n\n- {t} in short.\n\n" for t in topics)
    (folder / "notes.md").write_text(f"# {name}\n\n{body}" + (f"## Formula sheet\n\n{formulas}\n" if formulas else ""), encoding="utf-8")
    (folder / "meta.json").write_text(json.dumps({"title": f"About {name}", "lang": "en"}))
    if quiz:
        (folder / "study.json").write_text(json.dumps({
            "cards": [{"topic": topics[0], "q": f"{name}?", "a": "yes"}],
            "quiz": [{"topic": topics[0], "q": f"{name} question {i}", "options": ["a", "b", "c"], "answer": i % 3, "why": ""}
                     for i in range(quiz)]}))
    return folder


def test_course_from_three_lectures(tmp_path):
    folders = [notes(tmp_path / "n", "one", ["Triangles", "Squares"], "$$a^2 + b^2 = c^2$$\n\nThe long side.\n\n$$E = mc^2$$\n\nEnergy.", 60),
               notes(tmp_path / "n", "two", ["Circles"], "**Long side**\n\n$$a^{2}+b^{2} = c^2 $$\n\n**Area**\n\n$$A = \\pi r^2$$", 5),
               notes(tmp_path / "n", "old", [])]
    out = tmp_path / "course"
    out.mkdir()
    ai = llm.MockBackend()
    meta = course.make_course("Geometry", folders, out, Settings(), Silent(), backend_override=ai)
    md = (out / "notes.md").read_text(encoding="utf-8")
    assert len(ai.calls) == 1 and "Long text" not in ai.calls[0].prompt and "Circles in short" in ai.calls[0].prompt
    # The page says which lectures are in it and which is not.
    assert "| Lecture 1: About one | 2 topics, 60 questions to draw from |" in md
    assert "| Lecture 3: About old | No. Its notes have no section summaries." in md
    assert "(Lecture 99)" not in md and "(Lectures 1 and 2)" in md and "We use the first" in md
    assert "## Lecture 2: About two\n\n### Circles\n\n- Circles in short." in md
    # The same formula is shown once, and says where else it was.
    sheet = md.split("## Formula sheet")[1].split("## Mixed test")[0]
    assert sheet.count("c^2 ") + sheet.count("c^2$") == 2 and "The long side.\n\n*Also in Lecture 2.*" in sheet
    assert "**Area**\n\n$$A = \\pi r^2$$" in sheet
    study = json.loads((out / "study.json").read_text(encoding="utf-8"))
    from_two = [q for q in study["quiz"] if q["topic"].startswith("Lecture 2: About two. Circles")]
    assert len(study["quiz"]) == course.TEST_LENGTH and len(from_two) == 5 and len(study["cards"]) == 2
    assert md.count("**Question ") == course.TEST_LENGTH and "*Lecture 2: About two. Circles*" in md
    phone = (out / "phone-pack.html").read_text(encoding="utf-8")
    assert "Circles in short." in phone and "How the course fits together" in phone and "questions to draw from" not in phone
    assert meta["lectures"][2]["problem"] and (out / "notes.html").exists()


def test_course_without_ai_and_without_any_summary(tmp_path, capsys):
    good, old = notes(tmp_path / "n", "one", ["Triangles"]), notes(tmp_path / "n", "old", [])
    out = tmp_path / "c"
    out.mkdir()
    assert main(["course", str(good), str(old), "-o", str(out), "--name", "G", "--backend", "none", "--json"]) == 0
    md = (out / "notes.md").read_text(encoding="utf-8")
    assert "Triangles in short." in md and "without AI" in md and "Mixed test" not in md
    assert main(["course", str(old), "-o", str(out), "--name", "G", "--backend", "none", "--json"]) == 2
    assert "Press Remake" in capsys.readouterr().out


@pytest.mark.parametrize("sheet, want", [
    ("- $E = mc^2$: energy\n- $F = ma$: force", ["- $E = mc^2$: energy", "- $F = ma$: force"]),
    ("| Formula | Meaning |\n| --- | --- |\n| $E = mc^2$ | energy |\n| $F = ma$ | force |", ["- $E = mc^2$: energy", "- $F = ma$: force"]),
    ("$$E = mc^2$$\n\nEnergy.\n\n- $m$ is mass\n\n$$F = ma$$\n\nForce.", ["$$E = mc^2$$\n\nEnergy.\n\n- $m$ is mass", "$$F = ma$$\n\nForce."]),
    ("Energy:\n\n$$\nE = mc^2\n$$\n\n- $m$ is mass\n\nForce:\n\n$$F = ma$$", ["Energy:\n\n$$\nE = mc^2\n$$\n\n- $m$ is mass", "Force:\n\n$$F = ma$$"]),
    ("### Energy\n\n$$E = mc^2$$\n\nIn joules.\n\n### Force\n\n$$F = ma$$", ["**Energy**\n\n$$E = mc^2$$\n\nIn joules.", "**Force**\n\n$$F = ma$$"]),
    ("### Mechanics\n\n$$E = mc^2$$\n\nEnergy.\n\n$$F = ma$$\n\nForce.", ["$$E = mc^2$$\n\nEnergy.", "$$F = ma$$\n\nForce."]),
])
def test_formula_sheets_of_every_layout(sheet, want):
    assert course._entries(sheet) == want


def test_a_long_course_is_shared_fairly():
    long = course.Lecture(1, "Long", recaps=[("T", "x" * 90000)])
    short = course.Lecture(2, "Short", recaps=[("S", "all of it")])
    text = course.source_for_ai([long, short])
    assert len(text) < course.SOURCE_LIMIT + 200 and "all of it" in text
