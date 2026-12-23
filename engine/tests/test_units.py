import sys
import types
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

    class Flaky(llm.Backend):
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


def speech_setup(monkeypatch, memory=None):
    import sys
    import types

    import numpy as np

    from lecturenotes import transcribe as tr

    tried = []

    class FakeModel:
        def __init__(self, name, device, compute_type):
            tried.append((name, device))

        def transcribe(self, audio, **kw):
            seg = types.SimpleNamespace(start=0.0, end=1.0, text=" hello ")
            return iter([seg]), types.SimpleNamespace(duration=1.0)

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=FakeModel))
    monkeypatch.setitem(sys.modules, "ctranslate2", types.SimpleNamespace(get_cuda_device_count=lambda: 1))
    monkeypatch.setattr(tr, "_load_wav", lambda p: np.zeros(16000, dtype=np.float32))
    monkeypatch.setattr(tr, "card_memory_mb", lambda: memory)
    monkeypatch.setattr(tr, "small_model", lambda: "small")
    return tr, tried


def test_speech_falls_back_when_the_card_fails(monkeypatch, tmp_path):
    tr, tried = speech_setup(monkeypatch)

    def broken(wav, name, *rest):
        tried.append((name, "cuda"))
        raise tr.TranscribeError("CUDA out of memory")
    monkeypatch.setattr(tr, "_run_on_card", broken)
    out = tr.transcribe(tmp_path / "x.wav", "Speaker", "auto")
    assert tried == [("large-v3", "cuda"), ("small", "cuda"), ("small", "cpu")] and out[0].text == "hello"


def test_speech_model_choice():
    from lecturenotes import transcribe as tr

    small = tr.small_model()
    # No card: never the large model by itself.
    assert tr.attempts("auto", 0, None) == [(small, "cpu", "int8")]
    # A card with little memory does not get the large model.
    assert [a[:2] for a in tr.attempts("auto", 1, 4096)] == [(small, "cuda"), (small, "cpu")]
    assert [a[0] for a in tr.attempts("auto", 1, 8192)] == ["large-v3", small, small]
    assert [a[:2] for a in tr.attempts("medium", 1, 4096)] == [("medium", "cuda"), ("medium", "cpu")]


def test_hinglish_class_uses_its_own_model_and_falls_back(monkeypatch, tmp_path):
    from lecturenotes import transcribe as tr

    small = tr.small_model()
    assert tr.plan("auto", "hi", 0, None) == [(small, "cpu", "int8", "hi")]
    assert tr.plan("auto", "hinglish", 0, None) == [(tr.HINGLISH_SMALL, "cpu", "int8", "en"), (small, "cpu", "int8", "")]
    assert tr.plan("auto", "hinglish", 1, 8192)[0] == (tr.HINGLISH_LARGE, "cuda", "int8_float16", "en")
    assert tr.plan("auto", "hinglish", 1, 2048)[0][0] == tr.HINGLISH_SMALL
    assert tr.plan("large-v3", "hinglish", 0, None)[0][:2] == (tr.HINGLISH_LARGE, "cpu")

    heard, warned = [], []

    def run(cls, name, device, compute, audio, language, *rest):
        heard.append((name, language))
        if "/" in name:
            raise RuntimeError("the model is gone")
        return [tr.Segment(0, 1, "ok")]
    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=None))
    monkeypatch.setattr(tr, "cards_found", lambda: 0)
    monkeypatch.setattr(tr, "_load_wav", lambda p: None)
    monkeypatch.setattr(tr, "_run_whisper", run)
    prog = types.SimpleNamespace(info=lambda m: None, warn=warned.append)
    assert tr.transcribe(tmp_path / "x.wav", "Class", "auto", "hinglish", prog)[0].text == "ok"
    assert heard == [(tr.HINGLISH_SMALL, "en"), (small, "")] and "the model is gone" in warned[0]


def test_hindi_question_words_in_english_letters():
    assert is_question("Sir ye base case kyun chahiye hota hai.")
    assert not is_question("Aaj hum recursion padhenge aur base case dekhenge.")


CARD = """
import json, os, sys
job = json.loads(sys.argv[-1])
print(json.dumps({"start": 0.0, "end": 1.5, "text": "first line"}), flush=True)
if job["name"] == "crash":
    os._exit(134)
if job["name"] == "error":
    print(json.dumps({"error": "out of memory"}), flush=True)
    sys.exit(1)
print(json.dumps({"finished": True}))
"""


def test_a_crash_on_the_card_is_only_an_error_here(monkeypatch, tmp_path):
    import subprocess
    import sys

    import pytest

    from lecturenotes import transcribe as tr

    script = tmp_path / "card.py"
    script.write_text(CARD)
    real = subprocess.Popen
    monkeypatch.setattr(tr.subprocess, "Popen", lambda cmd, **kw: real([sys.executable, str(script), cmd[-1]], **kw))
    out = tr._run_on_card("x.wav", "good", "float16", "", "Meeting", None, 2.0)
    assert [(s.text, s.speaker) for s in out] == [("first line", "Meeting")]
    with pytest.raises(tr.TranscribeError, match="134"):
        tr._run_on_card("x.wav", "crash", "float16", "", "Meeting", None, 2.0)
    with pytest.raises(tr.TranscribeError, match="out of memory"):
        tr._run_on_card("x.wav", "error", "float16", "", "Meeting", None, 2.0)


def test_language_tags():
    from lecturenotes.lang import language_tag

    assert [language_tag(x) for x in ("English", "hindi", "हिन्दी", "pt-BR", "Simple Hindi with English terms", "Klingon", "")] \
        == ["en", "hi", "hi", "pt-BR", "hi", "", ""]


def test_captions(tmp_path):
    from lecturenotes.captions import write_captions
    from lecturenotes.transcribe import parse_subtitles

    segs = [Segment(3661.5, 3663.25, "x < y --> z", "Meeting"), Segment(1, 1, "Hi\nthere", "Me")]
    assert write_captions(segs, tmp_path) == ["transcript.srt", "transcript.vtt"]
    srt = (tmp_path / "transcript.srt").read_text(encoding="utf-8")
    assert srt.startswith("1\n00:00:01,000 --> 00:00:02,000\nMe: Hi there\n\n2\n01:01:01,500 --> 01:01:03,250\n")
    vtt = (tmp_path / "transcript.vtt").read_text(encoding="utf-8")
    assert vtt.startswith("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n") and "x &lt; y -&gt; z" in vtt
    assert [s.start for s in parse_subtitles(srt)] == [1.0, 3661.5]
    assert write_captions([Segment(0, 0, "no times")], tmp_path) == [] and not (tmp_path / "transcript.srt").exists()


def test_receipt():
    from lecturenotes.coverage import receipt, track

    t = track("Class", [Segment(5, 100, "a"), Segment(50, 90, "b"), Segment(200, 300, "c")], 420)
    assert t["gaps"] == [[100, 200], [300, 420]]
    r = receipt([t], 3, [2])
    assert r["recorded"] == 420 and r["covered"] == 200 and r["failed_parts"] == [2] and r["no_speech"] == []
    assert receipt([], 1, []) is None
    mute = receipt([track("Mute", [], 30)], 1, [])
    assert mute["no_speech"] == ["Mute"] and mute["covered"] == 0
