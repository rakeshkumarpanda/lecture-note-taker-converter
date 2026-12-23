"""Kept work, full Remake, cards and quiz, the phone pack and the links to the recording."""
import json
import re
import shutil
import subprocess

import pytest
from conftest import FFMPEG, write_video

from lecturenotes import cards, keep, llm, phone
from lecturenotes.cli import main
from lecturenotes.config import Settings
from lecturenotes.pipeline import run
from lecturenotes.progress import Silent

needs_ffmpeg = pytest.mark.skipif(not FFMPEG, reason="ffmpeg not installed")


class Dies(llm.MockBackend):
    """Works for a number of requests, then hits its limit."""
    def __init__(self, good: int):
        super().__init__()
        self.good = good

    def generate(self, req):
        if len(self.calls) >= self.good:
            raise llm.BackendError("usage limit reached")
        return super().generate(req)


def lecture(tmp_path):
    srt = tmp_path / "class.srt"
    srt.write_text("\n\n".join(f"{i + 1}\n00:0{i}:00,000 --> 00:0{i}:50,000\nProf: " + f"Point {i} about trees. " * 12
                               for i in range(6)), encoding="utf-8")
    return srt


def test_a_stopped_run_goes_on_from_the_failed_part(tmp_path):
    out = tmp_path / "out"
    s = Settings(max_section_chars=600, review="off")
    first = run([str(lecture(tmp_path))], out, s, Silent(), backend_override=Dies(2))
    assert first["parts"] >= 3 and first["ai_parts"] == 2 and (out / keep.PARTS).is_dir()
    second = llm.MockBackend()
    meta = run([], out, s, Silent(), backend_override=second, material=keep.load_material(out))
    parts = [c for c in second.calls if "This is part" in c.prompt]
    assert meta["ai_parts"] == meta["parts"] and len(parts) == meta["parts"] - 2
    assert not (out / keep.PARTS).exists()
    # Everything was finished, so a new Remake writes every part anew.
    third = llm.MockBackend()
    run([], out, s, Silent(), backend_override=third, material=keep.load_material(out))
    assert len([c for c in third.calls if "This is part" in c.prompt]) == meta["parts"]


def recording(tmp_path, title="Trees, week 2"):
    rec = tmp_path / "rec"
    rec.mkdir()
    video = write_video(tmp_path / "screen.webm", [("Pythagoras", 6), ("Proof", 8), ("Code", 8)])
    shutil.copyfile(video, rec / "screen.webm")
    subprocess.run([FFMPEG, "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=300:duration=22", "-c:a",
                    "libopus", str(rec / "meeting.webm")], check=True)
    (rec / "session.json").write_text(json.dumps({
        "title": title, "duration": 100, "files": {"meeting": "meeting.webm", "screen": "screen.webm"},
        "bookmarks": [{"time": 10, "label": "Exam hint"}], "doubts": [{"time": 13, "text": "Why squares?"}]}))
    return rec


@needs_ffmpeg
def test_bad_slides_are_taken_out_before_the_ai_writes(tmp_path, fake_whisper, capsys):
    out = tmp_path / "out"
    base = [str(recording(tmp_path)), "-o", str(out), "--backend", "mock", "--json"]
    assert main(["process", *base, "--check-slides"]) == 0
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["check_slides"] == 3
    assert not (out / "notes.md").exists()
    images = [s.image for s in keep.load_material(out).slides]
    (out / "keep.txt").write_text("mine")
    assert main(["rebuild", str(out), "--backend", "mock", "--json", f"--without-slide={images[1]}",
                 "--without-slide=keep.txt"]) == 0
    notes = (out / "notes.md").read_text(encoding="utf-8")
    assert images[1] not in notes and images[2] in notes and "Trees, week 2" in notes
    assert not (out / images[1]).exists() and (out / "keep.txt").exists()
    assert json.loads((out / "meta.json").read_text())["slides"] == 2


def test_nothing_waits_for_a_check_without_a_video(tmp_path):
    out = tmp_path / "out"
    assert main(["process", str(lecture(tmp_path)), "-o", str(out), "--backend", "mock", "--json", "--check-slides"]) == 0
    assert (out / "notes.md").exists()


@needs_ffmpeg
def test_remake_keeps_slide_times_marks_and_title(tmp_path, fake_whisper):
    out = tmp_path / "out"
    meta = run([str(recording(tmp_path))], out, Settings(), Silent(), backend_override=llm.MockBackend())
    before = (out / "notes.md").read_text(encoding="utf-8")
    moments = json.loads((out / "moments.json").read_text())
    assert main(["rebuild", str(out), "--backend", "mock", "--json"]) == 0
    assert (out / "notes.md").read_text(encoding="utf-8") == before
    assert "Exam hint" in before and before.startswith("# Trees, week 2")
    assert json.loads((out / "moments.json").read_text()) == moments
    after = json.loads((out / "meta.json").read_text())
    assert after["receipt"] == meta["receipt"] and after["slides"] == meta["slides"]
    # 22 s of speech in a recording of 100 s
    assert meta["receipt"]["recorded"] == 100 and meta["receipt"]["covered"] == 22
    assert meta["receipt"]["gaps"] == [{"start": 22, "end": 100}]


@needs_ffmpeg
def test_moments_use_times_from_the_recording(tmp_path, fake_whisper):
    out = tmp_path / "out"
    rec = recording(tmp_path)
    run([str(rec)], out, Settings(), Silent(), backend_override=llm.MockBackend())
    m = json.loads((out / "moments.json").read_text())
    assert m["media"] == {"path": str((rec / "meeting.webm").resolve())}
    assert m["topics"] == {"topic-1": 0.0} and m["questions"] == {"1": 13.0}
    times = list(m["slides"].values())
    assert len(times) == 3 and times == sorted(times) and abs(times[1] - 6) < 2 and abs(times[2] - 14) < 2
    page = (out / "notes.html").read_text(encoding="utf-8")
    assert "moments.json" not in page and "meeting.webm" not in page


def test_old_notes_keep_their_title_on_remake(tmp_path):
    out = tmp_path / "out"
    run([str(lecture(tmp_path))], out, Settings(), Silent(), backend_override=llm.MockBackend())
    (out / keep.MATERIAL).unlink()
    meta = json.loads((out / "meta.json").read_text())
    (out / "meta.json").write_text(json.dumps({**meta, "title": "My own title"}))
    assert main(["rebuild", str(out), "--backend", "mock", "--json"]) == 0
    assert (out / "notes.md").read_text(encoding="utf-8").startswith("# My own title")
    # Damaged file: treated like old notes.
    (out / keep.MATERIAL).write_text("{")
    assert keep.load_material(out) is None


def test_cards_are_written_from_every_topic_in_full():
    long = "\n\n".join(f"Fact {i} is here." for i in range(4000))
    bodies = [f"## Trees\n\n### How and why it works\n\n{long}\n\n### Practice problems\n\nSECRET",
              "## Heaps\n\n### Key ideas\n\nA plain paragraph.\n\n- one\n- two\n- three"]
    got = cards.chunks(bodies)
    text = "\n".join(got)
    assert all(f"Fact {i} is here." in text for i in range(4000)) and "A plain paragraph." in text
    assert all(f"- {w}" in text for w in ("one", "two", "three")) and "SECRET" not in text
    assert len(got) > 1 and max(map(len, got)) < cards.CHUNK * 1.1
    assert all(c.startswith("## ") for c in got)


def test_card_reader_leaves_out_broken_entries():
    text = """Sure!
=== CARD
TOPIC: ## Trees
Q: What is a leaf?
A: A node with no children.
B. is not a field here.

**=== QUIZ ===**
**TOPIC:** Trees
Q: Which is right?
A) one
B) two
C) three
D) four
ANSWER: C) three
WHY: Because.

=== QUIZ
Q: No answer given
A: x
B: y

=== QUIZ
Q: Two choices the same
A: x
B: x
ANSWER: A

=== CARD
Q: Half a card"""
    c, q = cards.parse(text)
    assert c == [{"topic": "Trees", "q": "What is a leaf?", "a": "A node with no children.\nB. is not a field here."}]
    assert q == [{"topic": "Trees", "q": "Which is right?", "options": ["one", "two", "three", "four"], "answer": 2, "why": "Because."}]
    assert cards.flashcard_lines(c) == "What is a leaf?\tA node with no children. B. is not a field here.\n"


def test_quiz_is_data_and_in_the_notes(tmp_path):
    out = tmp_path / "out"
    meta = run([str(lecture(tmp_path))], out, Settings(notes_language="Hindi"), Silent(), backend_override=llm.MockBackend())
    data = json.loads((out / meta["study"]).read_text(encoding="utf-8"))
    assert data["quiz"][0]["answer"] == 1 and data["language"] == "hi"
    md = (out / "notes.md").read_text(encoding="utf-8")
    assert "**Question 1.** What does" in md and "**B) $c^2$**" in md and md.count("## Self-test quiz") == 1
    assert '<html lang="hi">' in (out / "notes.html").read_text(encoding="utf-8")
    assert meta["subtitles"] == ["transcript.srt", "transcript.vtt"]


def test_phone_pack_is_one_file_without_links_or_names(tmp_path):
    notes = ("# T\n\n## Trees\n\n### Questions from the lecture\n\n**Asha asked:** Why?\n\n### Section summary\n\n"
             "- A [link](https://example.com) and $h = \\log_2 n$.\n- <img src=x onerror=alert(1)>\n")
    name = phone.make_phone_pack("A </title><script>", phone.summary_markdown(notes), [{"topic": "Trees", "q": "$x^2$?", "a": "</script><b>hi</b>"}],
                                 [], tmp_path, "en")
    page = (tmp_path / name).read_text(encoding="utf-8")
    assert "Asha" not in page and "<math" in page and "\\u003cmath" in page
    assert not re.search(r"(?:src|href)\s*=\s*[\"'][^\"']+", page) and "<img" not in page
    assert page.count("</script>") == 2 and "<title>A &lt;/title&gt;" in page
    assert phone.make_phone_pack("x", notes, [], [], tmp_path) is None and not (tmp_path / name).exists()
