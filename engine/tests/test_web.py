"""Video links: captions are used when present, chapters become bookmarks."""
import shutil
import sys
import types
from pathlib import Path

import pytest
from conftest import FFMPEG, write_video

from lecturenotes import llm, transcribe as tr
from lecturenotes.config import Settings
from lecturenotes.pipeline import run
from lecturenotes.progress import Silent

# Automatic YouTube captions repeat each line as the text scrolls.
AUTO_VTT = """WEBVTT
Kind: captions
Language: en

00:00:00.000 --> 00:00:02.500 align:start position:0%
today<00:00:00.500><c> we</c><00:00:00.900><c> prove</c><00:00:01.200><c> the</c>

00:00:02.500 --> 00:00:02.510 align:start position:0%
today we prove the
 

00:00:02.510 --> 00:00:05.000 align:start position:0%
today we prove the
Pythagoras<00:00:03.000><c> theorem.</c>

00:00:05.000 --> 00:00:05.010 align:start position:0%
Pythagoras theorem.
 

00:00:05.010 --> 00:00:08.000 align:start position:0%
Pythagoras theorem.
Why<00:00:05.500><c> does</c><00:00:06.000><c> it</c><00:00:06.500><c> need</c><00:00:07.000><c> a</c><00:00:07.200><c> right</c><00:00:07.500><c> angle?</c>
"""


def test_auto_captions_are_not_repeated():
    segs = tr.parse_captions(AUTO_VTT)
    text = " ".join(s.text for s in segs)
    assert text == "today we prove the Pythagoras theorem. Why does it need a right angle?"
    assert segs[0].start == 0.0


@pytest.mark.skipif(not FFMPEG, reason="needs ffmpeg")
def test_video_link_uses_captions_and_chapters(tmp_path, monkeypatch):
    video = write_video(tmp_path / "src.mp4", [("Pythagoras", 3), ("Proof by areas", 3)])
    seen = {}

    class FakeYDL:
        def __init__(self, opts):
            seen["opts"] = opts
            self.out = Path(opts["outtmpl"].replace("%(ext)s", "mp4"))

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=True):
            shutil.copy(video, self.out)
            self.out.with_name("web.en.vtt").write_text(AUTO_VTT, encoding="utf-8")
            return {"title": "Pythagoras explained", "uploader": "Maths Channel", "webpage_url": url,
                    "description": "Further reading: Euclid, Elements Book I.",
                    "chapters": [{"start_time": 0, "title": "Intro"}, {"start_time": 3, "title": "Proof"}],
                    "automatic_captions": {"en": []}, "subtitles": {}}

    monkeypatch.setitem(sys.modules, "yt_dlp", types.SimpleNamespace(YoutubeDL=FakeYDL))
    monkeypatch.setenv("LNC_NODE", "/path/to/node")

    def no_whisper(*a, **k):
        raise AssertionError("speech to text must not run when captions exist")

    monkeypatch.setattr(tr, "transcribe", no_whisper)
    out = tmp_path / "out"
    res = run(["https://www.youtube.com/watch?v=abc"], out, Settings(), Silent(), backend_override=llm.MockBackend())
    md = (out / "notes.md").read_text(encoding="utf-8")
    assert seen["opts"]["js_runtimes"]["node"]["path"] == "/path/to/node"
    assert seen["opts"]["writeautomaticsub"] is True
    assert "Pythagoras" in md
    assert list((out / "assets").glob("slide_*.png")), "slides from the video"
    meta = (out / "meta.json").read_text(encoding="utf-8")
    assert "Pythagoras explained" in meta or "Pythagoras explained" in md
