"""Find the questions people asked during the lecture and the answers given."""
from __future__ import annotations

import re

from .model import QAPair, Segment

_QWORDS = re.compile(
    r"^(what|why|how|when|where|which|who|whom|whose|is|are|was|were|do|does|did|can|could|will|would|"
    r"should|shall|may|might|isn't|aren't|don't|doesn't|didn't|can't|won't|so is|so does|sir|madam|professor)\b",
    re.I,
)
# Hindi question words written in English letters. In Hindi they can stand anywhere in the sentence.
_HINDI = re.compile(r"\b(kya|kyun|kyu|kyon|kaise|kaisa|kaisi|kab|kahan|kaun|kaunsa|kaunsi|konsa|kitna|kitne|kitni)\b", re.I)
_RHETORICAL = re.compile(r"\b(right|okay|ok|yeah|isn't it|you see|got it|clear)\?\s*$", re.I)


def is_question(text: str) -> bool:
    t = text.strip()
    if not t:
        return False
    if t.endswith("?"):
        return not _RHETORICAL.search(t) and len(t.split()) >= 3
    return bool(_QWORDS.match(t) or _HINDI.search(t)) and len(t.split()) >= 5 and t.endswith(("?", "."))


def find_qa(segments: list[Segment], max_answer_seconds: float = 120.0) -> list[QAPair]:
    """Pair each likely question with the speech that follows it.

    A question counts when it ends with a question mark, or when it starts with a
    question word and the speaker changes right after. Questions from "Me" (the
    user's mic) and from a different speaker than the main one are kept first.
    The answer is the following speech by other speakers, up to two minutes.
    """
    if not segments:
        return []
    counts: dict[str, int] = {}
    for s in segments:
        counts[s.speaker] = counts.get(s.speaker, 0) + len(s.text)
    main = max(counts, key=counts.get)
    multi = len(counts) > 1

    pairs: list[QAPair] = []
    i = 0
    while i < len(segments):
        seg = segments[i]
        nxt = segments[i + 1] if i + 1 < len(segments) else None
        asked_by_other = multi and seg.speaker != main
        speaker_changes = nxt is not None and nxt.speaker != seg.speaker
        if is_question(seg.text) and (asked_by_other or not multi or speaker_changes):
            answer: list[Segment] = []
            j = i + 1
            while j < len(segments) and segments[j].start - seg.end <= max_answer_seconds:
                if multi and segments[j].speaker == seg.speaker and answer:
                    break
                if multi and segments[j].speaker == seg.speaker and not answer:
                    # the same person keeps talking: their question continues
                    j += 1
                    continue
                answer.append(segments[j])
                if sum(len(a.text) for a in answer) > 1200:
                    break
                j += 1
            if answer and (asked_by_other or not multi or speaker_changes):
                # single-speaker lectures: keep only questions the speaker then answers
                pairs.append(QAPair(seg, answer))
                i = j
                continue
        i += 1
    if not multi:
        # A lone speaker asks many rhetorical questions. Keep the clearer ones only.
        pairs = [p for p in pairs if len(p.question.text.split()) >= 6][:40]
    return pairs
