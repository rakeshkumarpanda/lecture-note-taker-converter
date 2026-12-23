"""Slides beside a webcam, an animation or a playing video are found once each."""
import cv2
import numpy as np
import pytest

from conftest import slide_frame
from lecturenotes.slides import extract_slides

FPS = 4


def person(frame, i, box, rng, still=False):
    """A webcam picture: a room with a head and shoulders that sway, and camera noise."""
    x, y, w, h = box
    cam = np.full((h, w, 3), (120, 130, 110), np.uint8)
    cv2.rectangle(cam, (0, 0), (w // 4, h), (70, 60, 50), -1)
    dx = 0 if still else int(w * 0.14 * np.sin(i * 0.9) + rng.integers(-6, 7))
    dy = 0 if still else int(rng.integers(-5, 6))
    cv2.ellipse(cam, (w // 2 + dx, h + dy), (w // 3, h // 2), 0, 0, 360, (150, 60, 30), -1)
    cv2.circle(cam, (w // 2 + dx, h // 2 - h // 10 + dy), h // 5, (150, 180, 225), -1)
    frame[y:y + h, x:x + w] = cam


def make(path, parts, paint):
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), FPS, (1280, 720))
    i = 0
    for text, secs in parts:
        base = slide_frame(text)
        for _ in range(secs * FPS):
            frame = base.copy()
            paint(frame, i, text)
            vw.write(frame)
            i += 1
    vw.release()
    return path


def found(tmp_path, parts, paint):
    video = make(tmp_path / "v.avi", parts, paint)
    return [round(s.time) for s in extract_slides(video, tmp_path / "assets", board=False)]


LECTURE = [("One", 25), ("Two", 20), ("Three", 20), ("Two", 12), ("Four", 20)]


@pytest.mark.parametrize("box", [(1000, 20, 260, 180), (880, 440, 400, 280)], ids=["small", "large"])
def test_webcam_beside_slides(tmp_path, box):
    rng = np.random.default_rng(1)
    times = found(tmp_path, LECTURE, lambda f, i, t: person(f, i, box, rng))
    assert len(times) == 4, times
    assert times[0] < 14 and [abs(a - b) <= 3 for a, b in zip(times[1:], (25, 45, 77))] == [True] * 3, times


def test_person_who_sits_still_for_a_while(tmp_path):
    rng = np.random.default_rng(2)
    still = lambda i: 30 * FPS <= i < 42 * FPS  # noqa: E731
    times = found(tmp_path, [("One", 60), ("Two", 15)], lambda f, i, t: person(f, i, (1000, 20, 260, 180), rng, still(i)))
    assert len(times) == 2, times


def test_slide_after_a_video_is_not_missed(tmp_path):
    rng = np.random.default_rng(3)

    def paint(f, i, text):
        if text == "Video":
            f[:] = cv2.resize(rng.integers(0, 255, (18, 32, 3), np.uint8), (1280, 720), interpolation=cv2.INTER_NEAREST)
    times = found(tmp_path, [("One", 12), ("Video", 40), ("Two", 10), ("Three", 10)], paint)
    assert len(times) == 3 and abs(times[1] - 52) <= 5 and abs(times[2] - 62) <= 3, times


def test_video_inside_a_slide(tmp_path):
    """A clip plays in a slide. The slides before and after it are still found."""
    rng = np.random.default_rng(4)

    def paint(f, i, text):
        if text == "Clip":
            f[250:650, 500:1200] = cv2.resize(rng.integers(0, 255, (8, 14, 3), np.uint8), (700, 400), interpolation=cv2.INTER_NEAREST)
    times = found(tmp_path, [("One", 12), ("Clip", 30), ("Two", 12), ("Three", 12)], paint)
    assert len(times) == 4 and abs(times[2] - 42) <= 4 and abs(times[3] - 54) <= 3, times


def test_slide_that_builds_up_step_by_step(tmp_path):
    """Points that appear one after another are new content each time, not a webcam."""
    def paint(f, i, text):
        for n in range(min(5, i // (8 * FPS) + 1)):
            cv2.putText(f, f"Point {n}", (700, 330 + 60 * n), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (0, 0, 0), 4)
    times = found(tmp_path, [("Build", 44)], paint)
    assert len(times) == 5, times
