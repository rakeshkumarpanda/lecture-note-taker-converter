"""Subtitle files (SRT and WebVTT) from the transcript."""
from __future__ import annotations

from pathlib import Path

from .model import Segment

SHORTEST = 1.0          # seconds a line stays on screen, when its end is not known


def _time(seconds: float, dot: str) -> str:
    ms = max(0, round(seconds * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}{dot}{ms % 1000:03d}"


def write_captions(segments: list[Segment], out_dir: Path) -> list[str]:
    """Writes transcript.srt and transcript.vtt. A transcript without times gets no files."""
    lines = [s for s in sorted(segments, key=lambda s: s.start) if s.text.strip()]
    for name in ("transcript.srt", "transcript.vtt"):
        (Path(out_dir) / name).unlink(missing_ok=True)
    if not any(s.end > 0 for s in lines):
        return []
    many = len({s.speaker for s in lines}) > 1
    srt, vtt = [], ["WEBVTT\n"]
    for n, s in enumerate(lines, start=1):
        end = max(s.end, s.start + SHORTEST)
        text = " ".join(s.text.split()).replace("-->", "->")
        if many:
            text = f"{s.speaker}: {text}"
        srt.append(f"{n}\n{_time(s.start, ',')} --> {_time(end, ',')}\n{text}\n")
        safe = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        vtt.append(f"{_time(s.start, '.')} --> {_time(end, '.')}\n{safe}\n")
    (Path(out_dir) / "transcript.srt").write_text("\n".join(srt), encoding="utf-8")
    (Path(out_dir) / "transcript.vtt").write_text("\n".join(vtt), encoding="utf-8")
    return ["transcript.srt", "transcript.vtt"]
