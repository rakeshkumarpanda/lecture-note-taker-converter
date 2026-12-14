"""Automatic mode for your own voice.

No meeting app lets other programs read its mute button, so the app cannot
see when you unmute. It uses what happens around your speech instead:

* When you unmute to ask or answer, the others go quiet and listen. So the
  meeting sound is mostly silent while you talk.
* Then the conversation continues around you: someone asked just before you
  spoke, you asked a question, or someone replies right after you.

Side talk with someone in your room usually happens while the teacher keeps
talking, and nobody in the meeting reacts to it. Those turns are dropped.
"""
from __future__ import annotations

from .model import Segment

QUESTION_START = ("what", "why", "how", "when", "where", "which", "who", "is", "are", "can", "could", "does",
                  "do", "should", "would", "will", "sir", "ma'am", "madam", "professor", "excuse me", "sorry")


def _turns(segs: list[Segment], gap: float = 2.0) -> list[list[Segment]]:
    turns: list[list[Segment]] = []
    for s in sorted(segs, key=lambda x: x.start):
        if turns and s.start - turns[-1][-1].end <= gap:
            turns[-1].append(s)
        else:
            turns.append([s])
    return turns


def _overlap(a0: float, a1: float, segs: list[Segment]) -> float:
    total = 0.0
    for s in segs:
        total += max(0.0, min(a1, s.end) - max(a0, s.start))
    return total


def is_to_meeting(turn: list[Segment], meeting: list[Segment], reply_window: float = 12.0,
                  max_overlap: float = 0.35) -> tuple[bool, str]:
    start, end = turn[0].start, turn[-1].end
    length = max(0.5, end - start)
    text = " ".join(s.text for s in turn).strip()
    words = len(text.split())
    if words < 3:
        return False, "too short"
    talk_over = _overlap(start, end, meeting) / length
    if talk_over > max_overlap:
        return False, f"meeting kept talking ({talk_over:.0%} overlap)"
    before = [m for m in meeting if start - reply_window <= m.end <= start + 0.5]
    after = [m for m in meeting if end - 0.5 <= m.start <= end + reply_window]
    asked_me = any(m.text.strip().endswith("?") for m in before[-2:])
    i_asked = text.endswith("?") or text.lower().startswith(QUESTION_START)
    replied = bool(after)
    if asked_me or (i_asked and replied) or (replied and words >= 6):
        reason = "answered a question" if asked_me else "asked a question" if i_asked else "the meeting replied"
        return True, reason
    if not meeting:
        # No meeting sound at all (for example an in-room class recorded by the mic): keep it.
        return True, "no meeting sound to compare"
    return False, "no one in the meeting responded"


def filter_my_speech(mine: list[Segment], meeting: list[Segment],
                     forced_spans: list[tuple[float, float]] | None = None) -> tuple[list[Segment], list[str]]:
    """Keep your turns that were spoken to the meeting, plus anything said while the switch was on."""
    kept: list[Segment] = []
    log: list[str] = []
    forced_spans = forced_spans or []
    for turn in _turns(mine):
        start, end = turn[0].start, turn[-1].end
        if any(end >= a - 2 and start <= b + 2 for a, b in forced_spans):
            kept.extend(turn)
            log.append(f"kept {int(start)}s: voice switch was on")
            continue
        ok, why = is_to_meeting(turn, meeting)
        log.append(f"{'kept' if ok else 'dropped'} {int(start)}s: {why}")
        if ok:
            kept.extend(turn)
    return kept, log
