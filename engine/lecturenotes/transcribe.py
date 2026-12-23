"""Speech to text with Whisper, running on the user's own computer."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from .model import Segment
from .progress import Progress


class TranscribeError(RuntimeError):
    pass


CARD_MEMORY_MB = 6000     # graphics memory the large model needs, with room for the screen


def cards_found() -> int:
    """Graphics cards the speech engine itself can use. It does not need torch for this."""
    try:
        import ctranslate2  # type: ignore
        return int(ctranslate2.get_cuda_device_count())
    except Exception:
        return 0


def card_memory_mb() -> int | None:
    """Memory of the first graphics card, or None when it cannot be read."""
    try:
        proc = subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                              capture_output=True, text=True, timeout=15,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return int(proc.stdout.split()[0])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def small_model() -> str:
    return "small" if (os.cpu_count() or 2) >= 8 else "base"


def attempts(name: str, cards: int, memory: int | None) -> list[tuple[str, str, str]]:
    """(model, device, number type) to try, best first. The last one always runs on the main processor."""
    auto = not name or name == "auto"
    chosen = small_model() if auto else name
    out = []
    if cards:
        if auto and (memory is None or memory >= CARD_MEMORY_MB):
            out.append(("large-v3", "cuda", "float16"))
        out.append((chosen, "cuda", "float16"))
    out.append((chosen, "cpu", "int8"))
    return out


# "Hindi + English class" (trial). Oriserve's Hinglish models, Apache-2.0, turned into the form this
# speech engine reads. They write Hindi in English letters. They must be told the language is
# English, or they go back to Hindi script. The small one is meant for computers without a graphics card.
HINGLISH = "hinglish"
HINGLISH_LARGE = "itsskofficial/livewhisper-hinglish-prime"
HINGLISH_SMALL = "itsskofficial/livewhisper-hinglish-swift"


def plan(name: str, language: str, cards: int, memory: int | None) -> list[tuple[str, str, str, str]]:
    """(model, device, number type, language) to try, best first."""
    if language != HINGLISH:
        return [(*a, language) for a in attempts(name, cards, memory)]
    out = []
    if cards and (memory is None or memory >= CARD_MEMORY_MB):
        out.append((HINGLISH_LARGE, "cuda", "int8_float16", "en"))
    out.append((HINGLISH_LARGE if name in ("medium", "large-v3") else HINGLISH_SMALL, "cpu", "int8", "en"))
    # Should those not load, the usual model still makes a transcript.
    return out + [(*a, "") for a in attempts(name, cards, memory)]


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

    cards = cards_found()
    tries = plan(model_name, language, cards, card_memory_mb() if cards else None)
    for i, (name, device, compute, language) in enumerate(tries):
        if progress:
            progress.info(f"Loading speech model '{name}' on {where_is(device)}. The first run downloads it once.")
        try:
            if device == "cuda":
                return _run_on_card(wav, name, compute, language, speaker, progress, duration)
            return _run_whisper(WhisperModel, name, device, compute, _load_wav(wav), language, speaker, progress, duration)
        except Exception as exc:
            if i == len(tries) - 1:
                raise
            after = tries[i + 1]
            if progress:
                progress.warn(f"Speech to text with '{name}' on {where_is(device)} failed ({str(exc)[:120]}). "
                              f"Using '{after[0]}' on {where_is(after[1])}.")
    raise TranscribeError("Speech to text did not run.")  # not reached: the last attempt returns or raises


def where_is(device: str) -> str:
    return "the graphics card" if device == "cuda" else "the main processor"


def _run_on_card(wav, name, compute, language, speaker, progress, duration) -> list[Segment]:
    """Runs in a second process. A missing graphics library or too little memory can close the
    whole program without an error, and then only that second process is lost."""
    job = json.dumps({"wav": str(wav), "name": name, "compute": compute, "language": language, "duration": duration})
    start = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "lecturenotes"]
    proc = subprocess.Popen([*start, "speech-on-card", job], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding="utf-8", errors="replace",
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    errors: list[str] = []
    reader = threading.Thread(target=lambda: errors.extend(proc.stderr), daemon=True)
    reader.start()
    out: list[Segment] = []
    finished, problem = False, ""
    try:
        for line in proc.stdout:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if "text" in ev:
                out.append(Segment(ev["start"], ev["end"], ev["text"], speaker))
                if progress and duration:
                    progress.info(f"Transcribed {int(ev['end'])}s of {int(duration)}s ({speaker})")
            finished = finished or bool(ev.get("finished"))
            problem = ev.get("error") or problem
        proc.wait()
    finally:
        if proc.poll() is None:
            proc.kill()
    reader.join(timeout=5)
    if not finished:
        lines = [line.strip() for line in errors if line.strip()]
        raise TranscribeError(problem or (lines[-1] if lines else f"it closed with code {proc.returncode}"))
    return out


def speech_on_card(job: str) -> int:
    """The second process. Prints one JSON line for each stretch of speech."""
    from faster_whisper import WhisperModel

    j = json.loads(job)

    def say(**ev) -> None:
        print(json.dumps(ev), flush=True)      # fails when the app was closed, which ends this process too
    try:
        _run_whisper(WhisperModel, j["name"], "cuda", j["compute"], _load_wav(j["wav"]), j["language"], "", None,
                     j["duration"], each=lambda s: say(start=s.start, end=s.end, text=s.text))
    except BrokenPipeError:
        os._exit(1)
    except Exception as exc:
        say(error=str(exc)[:300] or type(exc).__name__)
        return 1
    say(finished=True)
    return 0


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


def _run_whisper(WhisperModel, name, device, compute, audio, language, speaker, progress, duration, each=None):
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
        if each:
            each(out[-1])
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
