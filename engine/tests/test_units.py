from pathlib import Path

from conftest import write_video
from lecturenotes import transcribe as tr
from lecturenotes.model import Material, Segment, Slide
from lecturenotes.notes import clean_ai_markdown, plain_english
from lecturenotes.qa import find_qa, is_question
from lecturenotes.render import markdown_to_html_body
from lecturenotes.segment import make_sections
from lecturenotes.slides import extract_slides


def test_slides_found_once_each(tmp_path):
    video = write_video(tmp_path / "talk.avi", [("Slide One", 4), ("Slide Two", 4), ("Slide One", 3), ("Slide Three", 4)])
    slides = extract_slides(video, tmp_path / "assets")
    assert len(slides) == 3, [s.time for s in slides]
    assert slides[0].time < 2 and 3.5 < slides[1].time < 6
    for s in slides:
        assert (tmp_path / s.image).exists()


def test_slides_ignore_quick_flashes(tmp_path):
    video = write_video(tmp_path / "flash.avi", [("Main", 4), ("Flash", 0.4), ("Main", 4)])
    assert len(extract_slides(video, tmp_path / "assets")) == 1


def test_parse_srt_and_vtt():
    srt = "1\n00:00:01,000 --> 00:00:04,500\nTeacher: Hello class\n\n2\n00:00:05,000 --> 00:00:07,000\nWhat is x?\n"
    segs = tr.parse_subtitles(srt)
    assert [s.text for s in segs] == ["Hello class", "What is x?"]
    assert segs[0].speaker == "Teacher" and segs[0].end == 4.5
    vtt = "WEBVTT\n\n00:01.000 --> 00:03.000\n<v Prof>Intro</v>\n"
    segs = tr.parse_subtitles(vtt)
    assert segs and segs[0].start == 1.0 and segs[0].text == "Intro"


def test_parse_plain_transcript():
    text = "[00:00:05] Prof: Start here.\n00:01:10 Student: Why is that?\nJust a line\n"
    segs = tr.parse_plain_transcript(text)
    assert segs[0].speaker == "Prof" and segs[0].start == 5
    assert segs[1].speaker == "Student" and segs[1].start == 70
    assert segs[2].text == "Just a line" and segs[2].start == 70


def test_questions_detected():
    segs = [Segment(0, 5, "Today we learn sorting.", "Prof"),
            Segment(5, 8, "Why is quicksort faster than bubble sort?", "Student"),
            Segment(8, 15, "Because it splits the list and does less work.", "Prof"),
            Segment(15, 18, "Okay, right?", "Prof")]
    qa = find_qa(segs)
    assert len(qa) == 1
    assert "quicksort" in qa[0].question.text and "splits" in qa[0].answer_text
    assert is_question("How does the cache know a line is stale?")
    assert not is_question("Okay, right?")


def test_sections_split_by_size_and_slides():
    segs = [Segment(i * 10, i * 10 + 9, "word " * 60, "Prof") for i in range(60)]
    slides = [Slide(index=i + 1, time=i * 100.0, image=None) for i in range(6)]
    m = Material(segments=segs, slides=slides)
    secs = make_sections(m, [], max_chars=4000)
    assert len(secs) >= 4
    assert sum(len(s.segments) for s in secs) == 60
    assert sorted(sl.index for s in secs for sl in s.slides) == [1, 2, 3, 4, 5, 6]


def test_sections_without_speech():
    m = Material(slides=[Slide(index=i, text="x" * 3000) for i in range(1, 9)], documents=[("a.txt", "y" * 30000)])
    secs = make_sections(m, [], max_chars=10000)
    assert sum(len(s.slides) for s in secs) == 8
    assert any(s.documents for s in secs)


def test_plain_english_keeps_code_and_maths():
    md = "We utilize this in order to commence.\n\n```python\nutilize = 1\n```\n\n$utilize$"
    out = plain_english(md)
    assert out.startswith("We use this to start.")
    assert "utilize = 1" in out and "$utilize$" in out


def test_clean_ai_markdown(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets/slide_001.png").write_bytes(b"x")
    raw = "Sure, here are the notes!\n\n# Topic\n\n![ok](assets/slide_001.png)\n![bad](assets/slide_999.png)"
    out = clean_ai_markdown(raw, tmp_path)
    assert out.startswith("## Topic")
    assert "slide_001" in out and "slide_999" not in out


def test_markdown_render_math_mermaid_toc():
    body, toc = markdown_to_html_body("# T\n\n## A b\n\n$x_1$ and\n\n$$\ny=2\n$$\n\n```mermaid\nflowchart TD\n A-->B\n```\n\n## C")
    assert '<span class="math inline">x_1</span>' in body
    assert '<div class="math block">' in body
    assert '<pre class="mermaid">' in body
    assert [t for _, t in toc] == ["A b", "C"]


def test_sections_from_screen_slides_without_speech():
    m = Material(slides=[Slide(index=1, time=0.0, image="a"), Slide(index=2, time=9.0, image="b")])
    secs = make_sections(m, [], max_chars=10000)
    assert len(secs) == 1 and [s.index for s in secs[0].slides] == [1, 2]


def test_ai_hiccup_is_retried_but_lasting_problem_moves_on(monkeypatch):
    from lecturenotes import llm

    monkeypatch.setattr(llm.FallbackWriter, "RETRY_WAITS", (0, 0))

    class Flaky:
        label, image_mode = "flaky AI", "text"

        def __init__(self, errors):
            self.errors = list(errors)
            self.calls = 0

        def generate(self, req):
            self.calls += 1
            if self.errors:
                raise llm.BackendError(self.errors.pop(0))
            return "ok"

    busy = Flaky(["Claude API error 529: overloaded", "connection reset by peer"])
    w = llm.FallbackWriter([busy])
    assert w.generate(lambda mode: None) == "ok" and busy.calls == 3

    limited = Flaky(["Claude failed: usage limit reached, resets at 5pm"])
    backup = Flaky([])
    w = llm.FallbackWriter([limited, backup])
    assert w.generate(lambda mode: None) == "ok"
    assert limited.calls == 1 and backup.calls == 1


def test_speech_falls_back_to_processor(monkeypatch, tmp_path):
    import sys
    import types

    import numpy as np

    from lecturenotes import transcribe as tr

    devices = []

    class FakeModel:
        def __init__(self, name, device, compute_type):
            devices.append(device)
            self.device = device

        def transcribe(self, audio, **kw):
            if self.device == "cuda":
                raise RuntimeError("Could not load library cudnn_ops64_9.dll")
            seg = types.SimpleNamespace(start=0.0, end=1.0, text=" hello ")
            return iter([seg]), types.SimpleNamespace(duration=1.0)

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=FakeModel))
    monkeypatch.setitem(sys.modules, "ctranslate2", types.SimpleNamespace(get_cuda_device_count=lambda: 1))
    monkeypatch.setattr(tr, "_load_wav", lambda p: np.zeros(16000, dtype=np.float32))
    out = tr.transcribe(tmp_path / "x.wav", "Speaker", "base")
    assert devices == ["cuda", "cpu"] and out[0].text == "hello"
