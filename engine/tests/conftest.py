import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np
import pytest

from lecturenotes import transcribe as tr
from lecturenotes.model import Segment

FFMPEG = shutil.which("ffmpeg")


def slide_frame(text: str, w=1280, h=720, color=(255, 255, 255)) -> np.ndarray:
    img = np.full((h, w, 3), color, dtype=np.uint8)
    cv2.putText(img, text, (80, 200), cv2.FONT_HERSHEY_SIMPLEX, 2.4, (20, 20, 20), 5)
    cv2.rectangle(img, (80, 300), (80 + 60 * len(text), 560), (200, 80, 40), -1)
    cv2.putText(img, "a^2 + b^2 = c^2", (100, 640), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (0, 0, 0), 3)
    return img


def write_video(path: Path, slides: list[tuple[str, float]], fps: int = 5, jitter: bool = True) -> Path:
    """Write a silent slide video. slides = [(text, seconds)]."""
    raw = path.with_suffix(".avi")
    vw = cv2.VideoWriter(str(raw), cv2.VideoWriter_fourcc(*"MJPG"), fps, (1280, 720))
    for text, secs in slides:
        base = slide_frame(text)
        for i in range(int(secs * fps)):
            frame = base.copy()
            if jitter:  # a moving mouse pointer must not count as a new slide
                x = 300 + (i * 7) % 600
                cv2.circle(frame, (x, 650), 6, (0, 0, 0), -1)
            vw.write(frame)
    vw.release()
    if path.suffix == ".avi":
        return raw
    subprocess.run([FFMPEG, "-loglevel", "error", "-y", "-i", str(raw), "-f", "lavfi", "-i",
                    "sine=frequency=440:sample_rate=16000", "-shortest", "-c:v", "libvpx" if path.suffix == ".webm"
                    else "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


@pytest.fixture
def fake_whisper(monkeypatch):
    """Replace speech to text with a fixed transcript so tests need no model download."""
    script = [
        (0, 5, "Welcome. Today we study the Pythagorean theorem for right triangles."),
        (5, 9, "In a right triangle a squared plus b squared equals c squared."),
        (9, 12, "Why does it only work for right triangles?"),
        (12, 17, "Good question. The proof needs the right angle to build the squares."),
        (17, 22, "Next we write Python code that computes the hypotenuse."),
    ]

    def fake(wav, speaker, model_name="auto", language="", progress=None, duration=0.0):
        segs = []
        for a, b, t in script:
            spk = speaker
            if speaker != "Me" and t.startswith("Why"):
                spk = "Student"
            segs.append(Segment(float(a), float(b), t, spk))
        if speaker == "Me":
            return [Segment(30.0, 33.0, "Can you repeat the formula for the hypotenuse?", "Me")]
        return segs

    monkeypatch.setattr(tr, "transcribe", fake)
    monkeypatch.setattr(tr, "whisper_available", lambda: True)
    return script
