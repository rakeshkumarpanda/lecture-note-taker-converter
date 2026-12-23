"""The receipt shown after the notes: how much was recorded and how much made it into the notes."""
from __future__ import annotations

from .model import Segment

QUIET = 60.0             # a stretch without speech counts as a gap from this many seconds


def gaps(segments: list[Segment], length: float) -> list[list[float]]:
    """Stretches of at least QUIET seconds in which no speech was found."""
    out: list[list[float]] = []
    if not segments:
        return [[0.0, round(length, 1)]] if length else []
    pos = 0.0
    for s in sorted(segments, key=lambda s: s.start):
        if s.start - pos >= QUIET:
            out.append([round(pos, 1), round(s.start, 1)])
        pos = max(pos, s.end)
    if length - pos >= QUIET:
        out.append([round(pos, 1), round(length, 1)])
    return out


def track(name: str, segments: list[Segment], length: float) -> dict:
    length = max([length, *(s.end for s in segments)])
    return {"name": name, "length": round(length, 1), "speech": bool(segments), "gaps": gaps(segments, length)}


def receipt(tracks: list[dict], parts: int, failed_parts: list[int]) -> dict | None:
    """None when nothing with a length was used, for example only slides."""
    recorded = sum(t["length"] for t in tracks)
    if not recorded:
        return None
    many = len(tracks) > 1
    quiet = [{"start": a, "end": b, **({"name": t["name"]} if many else {})} for t in tracks for a, b in t["gaps"]]
    return {"recorded": round(recorded, 1), "covered": round(recorded - sum(g["end"] - g["start"] for g in quiet), 1),
            "gaps": quiet, "no_speech": [t["name"] for t in tracks if not t["speech"]],
            "parts": parts, "failed_parts": failed_parts}
