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


def _ink(small: np.ndarray) -> int:
    """How much writing or drawing is on screen: pixels that stand out from their
    surroundings. Works for dark pen on a white board and chalk on a black board."""
    bg = cv2.medianBlur(small, 21)
    return int(np.count_nonzero(cv2.absdiff(small, bg) > 25))


class BoardTracker:
    """Catches writing on a board, real or digital, which slide finding misses.

    A board fills up a little at a time, so no single change is big enough to
    count as a new slide. Here the amount of writing is followed over time. When
    it drops (the board is wiped) or the whole picture changes (a scroll or a new
    page), the board as it was at its fullest is saved. That picture is the middle
    value of several frames taken at the fullest moment, so a trainer who walks
    in front of the board mostly disappears from it.
    """

    def __init__(self, min_ink_share: float = 0.004, min_seconds: float = 15.0, keep: int = 15):
        self.min_ink_share = min_ink_share
        self.min_seconds = min_seconds
        self.keep = keep
        self.reset(None)

    def reset(self, t: float | None) -> None:
        self.start = t
        self.peak = 0
        self.frames: list[tuple[int, float, np.ndarray]] = []  # (ink, time, frame)
        self.low = 0
        self.ref: np.ndarray | None = None

    def feed(self, frame: np.ndarray, small: np.ndarray, t: float) -> tuple[np.ndarray, float] | None:
        """Returns (picture, time) when a full board has just been finished."""
        ink = _ink(small)
        out = None
        cut = self.ref is not None and _changed(self.ref, small) > 35.0
        wiped = self.peak > 0 and ink < 0.6 * self.peak
        self.low = self.low + 1 if wiped else 0
        if cut or self.low >= 2:
            out = self.finish()
            self.reset(t)
        if self.start is None:
            self.start = t
        self.ref = small
        if ink >= 0.85 * self.peak:
            self.peak = max(self.peak, ink)
            # Frames with clearly less writing than the fullest board no longer count.
            self.frames = [f for f in self.frames if f[0] >= 0.85 * self.peak]
            h, w = frame.shape[:2]
            if w > 1600:
                frame = cv2.resize(frame, (1600, int(h * 1600 / w)), interpolation=cv2.INTER_AREA)
            self.frames.append((ink, t, frame))
            if len(self.frames) > self.keep:
                # Spread the kept frames over a longer time, so a trainer who stands
                # still for a while is still outvoted by frames where they are away.
                self.frames = self.frames[-1::-2][::-1]
        self._size = small.size
        return out

    def finish(self) -> tuple[np.ndarray, float] | None:
        if not self.frames or self.start is None:
            return None
        last_t = self.frames[-1][1]
        if last_t - self.start < self.min_seconds or self.peak < self.min_ink_share * getattr(self, "_size", 1):
            return None
        best = [f for f in self.frames if f[0] >= 0.85 * self.peak]
        shapes = {f[2].shape for f in best}
        if len(shapes) != 1:
            best = [best[-1]]
        last = best[-1][2]
        if len(best) < 3:
            return last, best[-1][1]
        picture = np.median(np.stack([f[2] for f in best]), axis=0).astype(np.uint8)
        # The middle value can drop the last few strokes, written after most frames
        # were taken. Thin new strokes in the last frame are put back. Big blobs (a
        # person or an arm) are left out.
        diff = cv2.cvtColor(cv2.absdiff(last, picture), cv2.COLOR_BGR2GRAY) > 40
        diff = diff.astype(np.uint8)
        k = max(9, last.shape[1] // 60)
        blobs = cv2.morphologyEx(diff, cv2.MORPH_OPEN, np.ones((k, k), np.uint8))
        blobs = cv2.dilate(blobs, np.ones((k, k), np.uint8))
        strokes = (diff > 0) & (blobs == 0)
        picture[strokes] = last[strokes]
        return picture, best[-1][1]


def extract_slides(video: str | Path, out_dir: str | Path, rel_prefix: str = "assets",
                   sample_seconds: float = 1.0, threshold: float = 0.2,
                   stable_samples: int = 2, start_index: int = 1,
                   progress: Progress | None = None, board: bool = True) -> list[Slide]:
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

    tracker = BoardTracker() if board else None

    def keep(frame, small, t, from_board=False):
        nonlocal last_kept, index
        # A board picture that matches a slide already kept adds nothing.
        limit = 3.0 if from_board else threshold
        if any(_changed(small, k) < limit for k in kept_small):
            if not from_board:
                last_kept = small
            return
        name = f"{'board' if from_board else 'slide'}_{index:03d}.png"
        cv2.imwrite(str(out_dir / name), frame)
        slides.append(Slide(index=index, image=f"{rel_prefix}/{name}", time=t, source=Path(video).name))
        kept_small.append(small)
        if not from_board:
            last_kept = small
        index += 1
        if progress:
            progress.info(f"Found {'board' if from_board else 'slide'} {index - 1} at {int(t)}s")

    def keep_board(done):
        if done is not None:
            picture, bt = done
            keep(picture, _small(picture), bt, from_board=True)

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
        if tracker is not None:
            keep_board(tracker.feed(frame, small, t))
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
    if tracker is not None:
        keep_board(tracker.finish())
    cap.release()
    slides.sort(key=lambda sl: sl.time)
    return slides


def copy_image_as_slide(src: str | Path, out_dir: str | Path, index: int, rel_prefix: str = "assets") -> Slide:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ext = Path(src).suffix.lower() or ".png"
    name = f"slide_{index:03d}{ext}"
    shutil.copyfile(src, out_dir / name)
    return Slide(index=index, image=f"{rel_prefix}/{name}", source=Path(src).name)
