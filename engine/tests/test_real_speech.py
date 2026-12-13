"""Real speech to text. Needs internet once (model download) and espeak-ng to make speech.

Run with: pytest -m slow
"""
import shutil
import subprocess

import pytest

from lecturenotes import transcribe as tr

pytestmark = pytest.mark.slow


@pytest.mark.skipif(not (shutil.which("espeak-ng") and tr.whisper_available()), reason="needs espeak-ng and faster-whisper")
def test_whisper_hears_the_lecture(tmp_path):
    wav = tmp_path / "speech.wav"
    text = "Today we study the Pythagorean theorem. Why does it only work for right triangles?"
    subprocess.run(["espeak-ng", "-s", "140", "-w", str(wav), text], check=True)
    segs = tr.transcribe(wav, "Meeting", model_name="tiny")
    heard = " ".join(s.text for s in segs).lower()
    assert "pythagorean" in heard or "theorem" in heard
    assert all(s.speaker == "Meeting" for s in segs)
