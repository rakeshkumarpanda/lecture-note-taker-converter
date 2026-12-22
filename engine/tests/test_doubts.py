"""Questions typed while recording: read, answered, placed under the right topic, kept for Remake."""
import json

from lecturenotes import doubts, llm
from lecturenotes.cli import main
from lecturenotes.config import Settings
from lecturenotes.model import Doubt, Section, Segment, Slide
from lecturenotes.pipeline import run
from lecturenotes.progress import Silent
from lecturenotes.render import markdown_to_html_body


def recording(tmp_path, questions):
    """A recording folder whose speech comes from a ready transcript, so no speech model is needed."""
    rec = tmp_path / "rec"
    rec.mkdir()
    (rec / "talk.json").write_text(json.dumps([
        {"start": 0, "end": 50, "speaker": "Meeting", "text": "A stack is last in, first out. " * 20},
        {"start": 60, "end": 110, "speaker": "Meeting", "text": "A queue is first in, first out. " * 20}]))
    (rec / "session.json").write_text(json.dumps(
        {"title": "Data structures", "files": {}, "attachments": ["talk.json"], "doubts": questions}))
    return rec


class Scripted(llm.MockBackend):
    """Writes known topics, and answers questions from a table."""
    replies: dict = {}

    def generate(self, req):
        if "STUDENT QUESTIONS\n" in req.prompt:
            self.calls.append(req)
            asked = req.prompt.split("STUDENT QUESTIONS\n")[1]
            return "\n\n".join(f"=== ANSWER {n} ===\n{r}" for n, r in self.replies.items() if f"QUESTION {n} (" in asked)
        text = super().generate(req)
        if text.startswith("## Topic 1"):
            return "## Stacks\n\nLast in, first out.\n\n```python\n## not a heading\n```\n\n## Uses of stacks\n\nUndo."
        if text.startswith("## Topic 2"):
            return "## Queues\n\nFirst in, first out."
        return text


def make(tmp_path, questions, replies):
    ai = Scripted()
    ai.replies = replies
    out = tmp_path / "out"
    meta = run([str(recording(tmp_path, questions))], out, Settings(max_section_chars=700, review="off"), Silent(),
               backend_override=ai)
    return meta, (out / "notes.md").read_text(encoding="utf-8"), ai, out


def test_answers_go_under_their_topic_and_say_if_the_lecture_covered_them(tmp_path):
    meta, md, ai, out = make(tmp_path, [
        {"time": 70, "text": "Is a queue fair?"},
        {"time": 20, "text": "Why  is it called a stack?"},
        {"time": 30, "text": "What is a deque?"},
    ], {1: "TOPIC: Stacks\nCOVERED: yes\nLike a stack of plates.",
        2: "**TOPIC:** Queues\n**COVERED:** No.\n# Deque\nBoth ends are open.",
        3: "TOPIC: Queues\nCOVERED: partly\nYes, in order of arrival."})
    assert meta["doubts"] == 3 and meta["doubts_answered"] == 3
    # Sorted by time, listed near the top with a link to each answer.
    top = md.split("## Your questions\n")[1].split("\n## ")[0]
    assert "[Question 1](#my-question-1) at 00:20: Why is it called a stack? *(covered in the lecture, under Stacks)*" in top
    stacks, rest = md.split("\n## Stacks\n")[1].split("\n## Uses of stacks\n")
    queues = rest.split("\n## Queues\n")[1].split("\n## ")[0]
    assert "Like a stack of plates." in stacks and "**Covered in the lecture.**" in stacks
    assert "## not a heading" in stacks                       # code is not taken for a topic
    # Question 2 was typed during part 1, but the lecture reached it later.
    assert "Both ends are open." in queues and "**Not covered in the lecture.**" in queues
    assert "#### Deque" in queues and "**Partly covered in the lecture.**" in queues
    assert md.count('<a id="my-question-') == 3
    # The heading appears once for a topic, even with several questions.
    assert queues.count("### Your questions answered") == 1


def test_skipped_question_is_asked_again_then_kept_with_what_was_said(tmp_path):
    meta, md, ai, _ = make(tmp_path, [{"time": 5, "text": "First one?"}, {"time": 6, "text": "Second one?"}],
                           {1: "TOPIC: Stacks\nCOVERED: yes\nDone."})
    asked = [c.prompt for c in ai.calls if "STUDENT QUESTIONS\n" in c.prompt]
    assert len(asked) == 2 and "QUESTION 1 (" not in asked[1].split("STUDENT QUESTIONS\n")[1]
    assert meta["doubts_answered"] == 1
    assert "Second one?" in md and "**Not answered yet.**" in md and "What was said around that time:" in md


def test_no_ai_keeps_the_questions(tmp_path):
    out = tmp_path / "out"
    meta = run([str(recording(tmp_path, [{"time": 65, "text": "Is a queue fair?"}]))], out, Settings(backend="none"), Silent())
    md = (out / "notes.md").read_text(encoding="utf-8")
    assert meta["doubts"] == 1 and meta["doubts_answered"] == 0
    assert "Is a queue fair?" in md and "not answered yet" in md


def test_remake_answers_the_questions_again(tmp_path):
    _, _, _, out = make(tmp_path, [{"time": 5, "text": "Why plates?"}], {1: "TOPIC: Stacks\nCOVERED: yes\nDone."})
    assert main(["rebuild", str(out), "--backend", "mock", "--json"]) == 0
    md = (out / "notes.md").read_text(encoding="utf-8")
    assert "Why plates?" in md and "The answer to question 1 is $c$." in md


def test_no_questions_leaves_the_notes_as_before(tmp_path):
    meta, md, ai, out = make(tmp_path, [], {})
    assert meta["doubts"] == 0 and "Your questions" not in md and not (out / doubts.SAVED_AS).exists()
    assert not any("STUDENT QUESTIONS" in c.prompt for c in ai.calls)


def test_damaged_entries_are_left_out():
    got = doubts.parse([{"time": "x", "text": "a"}, {"text": "  "}, "b", {"time": -4, "text": "c"}, None])
    assert [(d.time, d.text) for d in got] == [(0.0, "a"), (0.0, "c")]
    assert doubts.parse(None) == [] and doubts.parse({"a": 1}) == []


def test_question_text_shows_as_typed():
    body, _ = markdown_to_html_body(doubts.escape("Is a<b & a*b*c the <script> same as $x<y$ for $5?"))
    assert "a&lt;b &amp; a*b*c the &lt;script&gt; same" in body
    assert "x&lt;y</" in body and "for $5?" in body


def test_answer_cannot_break_the_page(tmp_path):
    got = doubts._clean("# Big\n![x](missing.png)\n```python\n# comment", tmp_path)
    assert got.startswith("#### Big") and "missing.png" not in got
    assert "\n# comment\n```" in got


def test_muted_recording_uses_slide_times_and_names_the_slide_on_screen():
    def part(n, t):
        return Section(n, None, None, [], [Slide(n, f"assets/slide_{n}.png", t)], [], [], [])
    secs = [part(1, 0.0), part(2, 50.0)]
    d = Doubt(60, "What is this?")
    assert doubts.section_for(d, secs) == 1
    assert doubts.slide_for(d, secs).index == 2


def test_long_lecture_keeps_the_part_of_the_question():
    secs = [Section(i + 1, i * 100.0, i * 100.0 + 99, [Segment(i * 100.0, i * 100.0 + 99, f"part{i} " + "x" * 13000)],
                    [], [], [], []) for i in range(8)]
    text, cut = doubts._lecture_text(secs, 6)
    assert cut and "part6 " in text and "part0 " not in text and len(text) < doubts.LECTURE_CHARS + 200
    assert text.index("part5") < text.index("part6") < text.index("part7")


def test_section_summary_stays_last_in_its_topic():
    md = "## A\n\ntext\n\n### Section summary\n\n- a\n\n## B\n\ntext\n\n### Section summary\n\n- b"
    got = doubts.insert_under(md, "A", "BLOCK")
    assert got.index("BLOCK") < got.index("### Section summary") and got.count("BLOCK") == 1
    got = doubts.insert_under(md, "unknown", "BLOCK")
    assert got.index("## B") < got.index("BLOCK") < got.rindex("### Section summary")


def test_summary_and_cheatsheet_leave_out_the_users_questions(tmp_path):
    from lecturenotes.study import KINDS, source_text

    _, md, _, _ = make(tmp_path, [{"time": 5, "text": "Why plates?"}], {1: "TOPIC: Stacks\nCOVERED: no\nOutside fact."})
    assert "Outside fact." in md
    for kind in KINDS.values():
        text = source_text(md, kind)
        assert "Last in, first out." in text and "Outside fact." not in text and "Why plates?" not in text
