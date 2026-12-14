"""Speech to text with Whisper, running on the user's own computer."""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

from .model import Segment
from .progress import Progress


class TranscribeError(RuntimeError):
    pass


def pick_model(name: str) -> str:
    if name and name != "auto":
        return name
    try:
        import torch  # type: ignore
        if torch.cuda.is_available():
            return "large-v3"
    except Exception:
        pass
    cpus = os.cpu_count() or 2
    return "small" if cpus >= 8 else "base"


def whisper_available() -> bool:
    try:
        import faster_whisper  # noqa: F401
        return True
    except Exception:
        return False


def transcribe(wav: str | Path, speaker: str, model_name: str = "auto", language: str = "",
               progress: Progress | None = None, duration: float = 0.0) -> list[Segment]:
    try:
        from faster_whisper import WhisperModel
    except Exception as exc:  # pragma: no cover - depends on install
        raise TranscribeError("Speech to text needs faster-whisper. Run: pip install faster-whisper") from exc

    name = pick_model(model_name)
    device, compute = "cpu", "int8"
    try:
        import ctranslate2  # type: ignore
        if ctranslate2.get_cuda_device_count() > 0:
            device, compute = "cuda", "float16"
    except Exception:
        pass
    if progress:
        progress.info(f"Loading speech model '{name}' on {device}. The first run downloads it once.")
    audio = _load_wav(wav)
    try:
        return _run_whisper(WhisperModel, name, device, compute, audio, language, speaker, progress, duration)
    except Exception as exc:
        if device == "cpu":
            raise
        # A graphics card often lacks a library (for example cuDNN on Windows). The
        # main processor always works, only slower.
        if progress:
            progress.warn(f"Speech to text on the graphics card failed ({str(exc)[:120]}). Using the main processor.")
        return _run_whisper(WhisperModel, name, "cpu", "int8", audio, language, speaker, progress, duration)


def _load_model(WhisperModel, name, device, compute, progress):
    """Loads the model, trying again if the first download is cut off."""
    waits = (5, 20, 60)
    for attempt, wait in enumerate((*waits, None)):
        try:
            return WhisperModel(name, device=device, compute_type=compute)
        except Exception as exc:
            low = str(exc).lower()
            network = any(w in low for w in ("connection", "timed out", "timeout", "temporarily", "429", "502",
                                              "503", "504", "reset", "network", "incomplete", "max retries"))
            if wait is None or not network:
                raise
            if progress:
                progress.info(f"The speech model download was interrupted. Trying again in {wait} seconds.")
            time.sleep(wait)


def _run_whisper(WhisperModel, name, device, compute, audio, language, speaker, progress, duration):
    model = _load_model(WhisperModel, name, device, compute, progress)
    seg_iter, info = model.transcribe(
        audio,
        language=language or None,
        vad_filter=True,
        beam_size=5,
        condition_on_previous_text=False,
    )
    total = duration or getattr(info, "duration", 0.0) or 0.0
    out: list[Segment] = []
    for s in seg_iter:
        text = s.text.strip()
        if not text:
            continue
        out.append(Segment(start=float(s.start), end=float(s.end), text=text, speaker=speaker))
        if progress and total:
            progress.info(f"Transcribed {int(s.end)}s of {int(total)}s ({speaker})")
    return out


def _load_wav(path: str | Path):
    """Read our 16 kHz mono WAV straight into numpy. Skips PyAV, whose versions often clash."""
    import wave

    import numpy as np

    with wave.open(str(path), "rb") as w:
        if w.getsampwidth() != 2 or w.getnchannels() != 1:
            return str(path)  # not our format: let faster-whisper decode it
        frames = w.readframes(w.getnframes())
        rate = w.getframerate()
    audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
    if rate != 16000:
        n = int(len(audio) * 16000 / rate)
        audio = np.interp(np.linspace(0, len(audio), n, endpoint=False), np.arange(len(audio)), audio).astype(np.float32)
    return audio


def diarize(wav: str | Path, segments: list[Segment], progress: Progress | None = None) -> list[Segment]:
    """Give each meeting segment a speaker label with pyannote, if installed."""
    token = os.environ.get("HF_TOKEN") or os.environ.get("HUGGINGFACE_TOKEN")
    try:
        from pyannote.audio import Pipeline  # type: ignore
    except Exception:
        if progress:
            progress.warn("Speaker labels skipped: pyannote.audio is not installed.")
        return segments
    if not token:
        if progress:
            progress.warn("Speaker labels skipped: set HF_TOKEN to a free Hugging Face token.")
        return segments
    pipe = Pipeline.from_pretrained("pyannote/speaker-diarization-3.1", use_auth_token=token)
    diar = pipe(str(wav))
    turns = [(t.start, t.end, label) for t, _, label in diar.itertracks(yield_label=True)]
    names: dict[str, str] = {}
    for seg in segments:
        best, overlap = None, 0.0
        for a, b, label in turns:
            ov = min(b, seg.end) - max(a, seg.start)
            if ov > overlap:
                best, overlap = label, ov
        if best:
            names.setdefault(best, f"Speaker {len(names) + 1}")
            seg.speaker = names[best]
    return segments


# ---------------------------------------------------------------- transcripts

_TS = re.compile(r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})")


def _secs(m: re.Match) -> float:
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3)) + int(m.group(4)) / 1000


def parse_subtitles(text: str, speaker: str = "Speaker") -> list[Segment]:
    """Read SRT or WebVTT text into segments."""
    out: list[Segment] = []
    blocks = re.split(r"\n\s*\n", text.replace("\r\n", "\n"))
    for block in blocks:
        lines = [l for l in block.strip().split("\n") if l.strip()]
        for i, line in enumerate(lines):
            if "-->" in line:
                times = list(_TS.finditer(line))
                if len(times) < 2:
                    times = list(re.finditer(r"(\d{1,2}):(\d{2})[,.](\d{1,3})", line))
                    if len(times) < 2:
                        break
                    start = int(times[0].group(1)) * 60 + int(times[0].group(2)) + int(times[0].group(3)) / 1000
                    end = int(times[1].group(1)) * 60 + int(times[1].group(2)) + int(times[1].group(3)) / 1000
                else:
                    start, end = _secs(times[0]), _secs(times[1])
                body = " ".join(lines[i + 1:])
                body = re.sub(r"<[^>]+>", "", body).strip()
                spk = speaker
                m = re.match(r"^([A-Z][\w .'-]{0,40}):\s+(.*)$", body)
                if m:
                    spk, body = m.group(1), m.group(2)
                if body:
                    out.append(Segment(start, end, body, spk))
                break
    return out


def parse_captions(text: str, speaker: str = "Speaker") -> list[Segment]:
    """Read WebVTT captions from a video site, including automatic ones.

    Automatic YouTube captions repeat each line two or three times as the text
    scrolls. Each line is kept once, at the time it first appears.
    """
    out: list[Segment] = []
    seen_last = ""
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        lines = [l for l in block.strip().split("\n") if l.strip()]
        for i, line in enumerate(lines):
            if "-->" not in line:
                continue
            times = list(_TS.finditer(line))
            if len(times) < 2:
                break
            start, end = _secs(times[0]), _secs(times[1])
            for raw in lines[i + 1:]:
                body = re.sub(r"<[^>]+>", "", raw).replace("&nbsp;", " ").replace("&amp;", "&")
                body = re.sub(r"\s+", " ", body).strip()
                if not body or body == seen_last or body in ("[Music]", "[Applause]"):
                    continue
                seen_last = body
                out.append(Segment(start, end, body, speaker))
            break
    # Join tiny caption lines into sentence sized pieces.
    merged: list[Segment] = []
    for seg in out:
        if merged and len(merged[-1].text) < 160 and seg.start - merged[-1].end < 1.5 \
                and not merged[-1].text.rstrip().endswith((".", "?", "!")):
            last = merged[-1]
            merged[-1] = Segment(last.start, max(last.end, seg.end), f"{last.text} {seg.text}", speaker)
        else:
            merged.append(seg)
    return merged


def parse_plain_transcript(text: str) -> list[Segment]:
    """Read a plain transcript. Lines like '00:12:01 Name: words' keep their time and name."""
    out: list[Segment] = []
    line_re = re.compile(r"^\[?(?:(\d{1,2}):)?(\d{1,2}):(\d{2})\]?\s*[-–]?\s*(?:([^:]{1,40}):\s+)?(.*)$")
    pos = 0.0
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = line_re.match(line)
        if m and m.group(5):
            h = int(m.group(1) or 0)
            t = h * 3600 + int(m.group(2)) * 60 + int(m.group(3))
            out.append(Segment(float(t), float(t), m.group(5).strip(), (m.group(4) or "Speaker").strip()))
            pos = float(t)
            continue
        spk = "Speaker"
        m2 = re.match(r"^([A-Z][\w .'-]{0,40}):\s+(.*)$", line)
        if m2:
            spk, line = m2.group(1), m2.group(2)
        out.append(Segment(pos, pos, line, spk))
    # fill end times
    for a, b in zip(out, out[1:]):
        if a.end <= a.start:
            a.end = max(b.start, a.start)
    return out
