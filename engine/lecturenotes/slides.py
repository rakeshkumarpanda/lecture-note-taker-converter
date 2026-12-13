"""Find each new slide in a screen recording and save it as an image."""
from __future__ import annotations

import shutil
from pathlib import Path

import cv2
import numpy as np

from .model import Slide
from .progress import Progress


def _small(frame: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    scale = 320.0 / max(w, 1)
    return cv2.resize(gray, (320, max(1, int(h * scale))), interpolation=cv2.INTER_AREA)


def _changed(a: np.ndarray, b: np.ndarray) -> float:
    """Percent of pixels that changed clearly between two small frames."""
    if a.shape != b.shape:
        return 100.0
    return float(np.count_nonzero(cv2.absdiff(a, b) > 40)) * 100.0 / a.size


def _is_blank(small: np.ndarray) -> bool:
    return float(small.std()) < 4.0


def extract_slides(video: str | Path, out_dir: str | Path, rel_prefix: str = "assets",
                   sample_seconds: float = 1.0, threshold: float = 0.2,
                   stable_samples: int = 2, start_index: int = 1,
                   progress: Progress | None = None) -> list[Slide]:
    """Walk the video, keep a frame each time the screen changes and then holds still.

    A frame counts as a new slide when more than `threshold` percent of its
    pixels changed clearly since the last kept frame, and it then holds still
    for `stable_samples` samples. This skips mouse moves and transitions.
    Frames that match a slide already kept are skipped, so going back to an
    earlier slide does not add a copy.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise RuntimeError(f"Could not open video {video}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 0
    if not fps or fps > 240 or fps != fps:
        fps = 30.0
    step = max(1, int(round(fps * sample_seconds)))

    slides: list[Slide] = []
    kept_small: list[np.ndarray] = []
    last_kept: np.ndarray | None = None
    candidate: tuple[np.ndarray, np.ndarray, float] | None = None
    candidate_count = 0
    frame_no = 0
    index = start_index

    def keep(frame, small, t):
        nonlocal last_kept, index
        if any(_changed(small, k) < threshold for k in kept_small):
            last_kept = small
            return
        name = f"slide_{index:03d}.png"
        cv2.imwrite(str(out_dir / name), frame)
        slides.append(Slide(index=index, image=f"{rel_prefix}/{name}", time=t, source=Path(video).name))
        kept_small.append(small)
        last_kept = small
        index += 1
        if progress:
            progress.info(f"Found slide {index - 1} at {int(t)}s")

    while True:
        ok = cap.grab()
        if not ok:
            break
        if frame_no % step != 0:
            frame_no += 1
            continue
        ok, frame = cap.retrieve()
        t_ms = cap.get(cv2.CAP_PROP_POS_MSEC)
        t = (t_ms / 1000.0) if t_ms and t_ms > 0 else frame_no / fps
        frame_no += 1
        if not ok or frame is None:
            continue
        small = _small(frame)
        if _is_blank(small):
            candidate, candidate_count = None, 0
            continue
        change = 100.0 if last_kept is None else _changed(last_kept, small)
        if change < threshold:
            candidate, candidate_count = None, 0
            continue
        if candidate is not None and _changed(candidate[1], small) < threshold / 2:
            candidate_count += 1
        else:
            candidate, candidate_count = (frame, small, t), 1
        if candidate_count >= stable_samples:
            keep(*candidate)
            candidate, candidate_count = None, 0
    # a slide shown only at the very end
    if candidate is not None:
        keep(*candidate)
    cap.release()
    return slides


def copy_image_as_slide(src: str | Path, out_dir: str | Path, index: int, rel_prefix: str = "assets") -> Slide:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ext = Path(src).suffix.lower() or ".png"
    name = f"slide_{index:03d}{ext}"
    shutil.copyfile(src, out_dir / name)
    return Slide(index=index, image=f"{rel_prefix}/{name}", source=Path(src).name)
