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


class _Fail(Exception):
    pass


def _fake_site(monkeypatch, video, *, caption_errors=0, caption_fatal=False, video_errors=0, video_fatal=False,
               audio_fatal=False, details_error=None, captions=True):
    """A stand-in for yt_dlp. Errors are raised the given number of times, like a busy site."""
    calls = {"details": 0, "captions": 0, "video": 0, "audio": 0}
    seen = {}
    left = {"captions": caption_errors, "video": video_errors}

    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts
            seen.setdefault("opts", opts)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=False):
            calls["details"] += 1
            if details_error:
                raise _Fail(details_error)
            auto = {"en": [{"ext": "json3", "url": "x"}, {"ext": "vtt", "url": "https://captions/en"}]} if captions else {}
            return {"title": "Pythagoras explained", "uploader": "Maths Channel", "webpage_url": url,
                    "description": "Further reading: Euclid, Elements Book I.", "language": "en",
                    "chapters": [{"start_time": 0, "title": "Intro"}, {"start_time": 3, "title": "Proof"}],
                    "automatic_captions": auto, "subtitles": {}}

        def urlopen(self, url):
            calls["captions"] += 1
            if caption_fatal:
                raise _Fail("ERROR: Unable to download video subtitles for 'en': HTTP Error 403: Forbidden")
            if left["captions"] > 0:
                left["captions"] -= 1
                raise _Fail("ERROR: Unable to download video subtitles for 'en': HTTP Error 429: Too Many Requests")
            return types.SimpleNamespace(read=lambda: AUTO_VTT.encode())

        def download(self, urls):
            audio_only = self.opts["format"] == "ba/b"
            calls["audio" if audio_only else "video"] += 1
            if audio_only and audio_fatal:
                raise _Fail("ERROR: Video unavailable")
            if not audio_only:
                if video_fatal:
                    raise _Fail("ERROR: Requested format is not available")
                if left["video"] > 0:
                    left["video"] -= 1
                    raise _Fail("ERROR: HTTP Error 429: Too Many Requests")
            out = Path(self.opts["outtmpl"].replace("%(ext)s", "mp4"))
            shutil.copy(video, out)

    monkeypatch.setitem(sys.modules, "yt_dlp", types.SimpleNamespace(YoutubeDL=FakeYDL))
    from lecturenotes.ingest import Ingestor
    monkeypatch.setattr(Ingestor, "_RETRY_WAITS", (0, 0, 0))
    return calls, seen


def _run(tmp_path):
    out = tmp_path / "out"
    meta = run(["https://www.youtube.com/watch?v=abc"], out, Settings(), Silent(), backend_override=llm.MockBackend())
    return out, meta


def _no_whisper(monkeypatch):
    def no_whisper(*a, **k):
        raise AssertionError("speech to text must not run when captions exist")
    monkeypatch.setattr(tr, "transcribe", no_whisper)


@pytest.fixture
def video(tmp_path):
    return write_video(tmp_path / "src.mp4", [("Pythagoras", 3), ("Proof by areas", 3)])


@pytest.mark.skipif(not FFMPEG, reason="needs ffmpeg")
def test_video_link_uses_captions_and_chapters(tmp_path, monkeypatch, video):
    calls, seen = _fake_site(monkeypatch, video)
    monkeypatch.setenv("LNC_NODE", "/path/to/node")
    _no_whisper(monkeypatch)
    out, _ = _run(tmp_path)
    md = (out / "notes.md").read_text(encoding="utf-8")
    assert seen["opts"]["js_runtimes"]["node"]["path"] == "/path/to/node"
    assert "Pythagoras" in md
    assert list((out / "assets").glob("slide_*.png")), "slides from the video"
    assert calls == {"details": 1, "captions": 1, "video": 1, "audio": 0}


@pytest.mark.skipif(not FFMPEG, reason="needs ffmpeg")
def test_busy_site_is_retried(tmp_path, monkeypatch, video):
    """HTTP 429 on captions and on the video: both are tried again and succeed."""
    calls, _ = _fake_site(monkeypatch, video, caption_errors=2, video_errors=1)
    _no_whisper(monkeypatch)
    out, _ = _run(tmp_path)
    assert calls["captions"] == 3 and calls["video"] == 2
    assert list((out / "assets").glob("slide_*.png"))


@pytest.mark.skipif(not FFMPEG, reason="needs ffmpeg")
def test_captions_failing_falls_back_to_speech(tmp_path, monkeypatch, video, fake_whisper):
    """The reported bug: captions give 429 every time. The notes must still be made."""
    calls, _ = _fake_site(monkeypatch, video, caption_errors=99)
    out, _ = _run(tmp_path)
    md = (out / "notes.md").read_text(encoding="utf-8")
    assert calls["captions"] == 4                      # first try + 3 retries
    assert "right triangle" in md.lower()              # words came from speech to text
    assert list((out / "assets").glob("slide_*.png"))


@pytest.mark.skipif(not FFMPEG, reason="needs ffmpeg")
def test_picture_failing_still_uses_captions(tmp_path, monkeypatch, video):
    calls, _ = _fake_site(monkeypatch, video, video_fatal=True)
    _no_whisper(monkeypatch)
    out, meta = _run(tmp_path)
    assert "Pythagoras" in (out / "notes.md").read_text(encoding="utf-8")
    assert calls["audio"] == 0                         # captions already give the words


@pytest.mark.skipif(not FFMPEG, reason="needs ffmpeg")
def test_no_captions_and_no_picture_uses_sound(tmp_path, monkeypatch, video, fake_whisper):
    calls, _ = _fake_site(monkeypatch, video, captions=False, video_fatal=True)
    out, _ = _run(tmp_path)
    assert calls["audio"] == 1
    assert "right triangle" in (out / "notes.md").read_text(encoding="utf-8").lower()


def test_unavailable_video_gives_plain_reason(tmp_path, monkeypatch):
    _fake_site(monkeypatch, None, details_error="ERROR: [youtube] abc: Private video. Sign in if you've been granted access")
    with pytest.raises(SystemExit) as e:
        _run(tmp_path)
    assert "Nothing could be read" in str(e.value)


def test_plain_reasons():
    from lecturenotes.ingest import Ingestor
    r = Ingestor._plain_reason(_Fail("ERROR: Unable to download video subtitles for 'en': HTTP Error 429: Too Many Requests"))
    assert "too many requests" in r and "A video playing on my computer" in r
    assert "robot" in Ingestor._plain_reason(_Fail("Sign in to confirm you're not a bot"))
    assert "private" in Ingestor._plain_reason(_Fail("Private video"))
