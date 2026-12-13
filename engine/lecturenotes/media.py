"""Small wrappers around ffmpeg."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


class MediaError(RuntimeError):
    pass


def find_ffmpeg(preferred: str = "") -> str:
    for cand in (preferred, os.environ.get("FFMPEG_PATH", ""), shutil.which("ffmpeg") or ""):
        if cand and Path(cand).exists():
            return cand
    try:  # pip package that ships a static binary
        import imageio_ffmpeg  # type: ignore
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        pass
    raise MediaError(
        "ffmpeg was not found. Install it (https://ffmpeg.org/download.html) "
        "or set FFMPEG_PATH. The desktop app ships its own copy."
    )


@dataclass
class Probe:
    duration: float
    has_audio: bool
    has_video: bool


def probe(path: str | Path, ffmpeg: str) -> Probe:
    """Read stream info from `ffmpeg -i` (ffprobe is not always shipped)."""
    proc = subprocess.run([ffmpeg, "-hide_banner", "-i", str(path)],
                          capture_output=True, text=True, errors="replace")
    err = proc.stderr
    dur = 0.0
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", err)
    if m:
        dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    has_video = bool(re.search(r"Stream #.*Video:", err)) and not re.search(r"Video: (png|mjpeg).*attached pic", err)
    has_audio = bool(re.search(r"Stream #.*Audio:", err))
    return Probe(dur, has_audio, has_video)


def extract_audio(src: str | Path, dst: str | Path, ffmpeg: str) -> Path:
    """Convert any audio or video file to 16 kHz mono WAV for speech to text."""
    dst = Path(dst)
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
           "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(dst)]
    proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if proc.returncode != 0 or not dst.exists():
        raise MediaError(f"Could not read audio from {Path(src).name}: {proc.stderr.strip()[-400:]}")
    return dst


def is_silent(wav: str | Path, ffmpeg: str, threshold_db: float = -50.0) -> bool:
    """True when a recording holds no real sound (for example a muted mic track)."""
    proc = subprocess.run([ffmpeg, "-hide_banner", "-i", str(wav), "-af", "volumedetect", "-f", "null", "-"],
                          capture_output=True, text=True, errors="replace")
    m = re.search(r"max_volume:\s*(-?[\d.]+|-inf) dB", proc.stderr)
    if not m:
        return False
    val = m.group(1)
    return val == "-inf" or float(val) < threshold_db


def remux_for_seeking(src: str | Path, dst: str | Path, ffmpeg: str) -> Path:
    """Browser recordings (WebM) often lack an index. Copy them into a seekable file."""
    dst = Path(dst)
    proc = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
                           "-an", "-c", "copy", str(dst)], capture_output=True, text=True)
    if proc.returncode != 0:
        # Fall back to a cheap re-encode when stream copy fails.
        proc = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-an",
                               "-c:v", "libx264", "-preset", "ultrafast", "-crf", "30", str(dst.with_suffix(".mp4"))],
                              capture_output=True, text=True)
        dst = dst.with_suffix(".mp4")
        if proc.returncode != 0:
            raise MediaError(f"Could not prepare video {Path(src).name}")
    return dst
