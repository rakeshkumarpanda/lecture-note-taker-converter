"""Links from the notes to the moment in the recording, used by the app's own notes view.

Every time comes from the recording (speech lines, slide times, questions). Times
written by the AI are never used. The page and the PDF themselves hold no links.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .doubts import Answer, topics
from .model import Material, Section
from .render import markdown_to_html_body

SAVED_AS = "moments.json"


def topic_times(sections: list[Section], bodies: list[str]) -> list[tuple[str, float]]:
    """(heading, seconds) for each topic. A topic starts at its first slide. Without one,
    it gets the start of its part, which is the closest time that is certain."""
    out = []
    for sec, body in zip(sections, bodies):
        start = sec.start if sec.start is not None else next((s.time for s in sec.slides if s.time is not None), None)
        if start is None:
            continue
        shown = {s.image: s.time for s in sec.slides if s.image and s.time is not None}
        pieces = re.split(r"(?=^## )", body, flags=re.M)
        first = True
        for head in topics(body):
            text = next((p for p in pieces if p.startswith(f"## {head}")), "")
            times = [shown[i] for i in re.findall(r"\]\(([^)]+)\)", text) if i in shown]
            out.append((head, start if first or not times else max(start, min(times))))
            first = False
    return out


def _plain(heading: str) -> str:
    toc = markdown_to_html_body(f"## {heading}")[1]
    return toc[0][1] if toc else heading


def save_moments(m: Material, sections: list[Section], bodies: list[str], answers: list[Answer], markdown: str,
                 out_dir: Path) -> bool:
    """Only for notes from one recording or video. With two, a time could mean either."""
    path = Path(out_dir) / SAVED_AS
    path.unlink(missing_ok=True)
    if len(m.media) != 1:
        return False
    found: dict[str, float] = {}
    toc = markdown_to_html_body(markdown)[1]
    pos = 0
    for heading, when in topic_times(sections, bodies):
        plain = _plain(heading)
        at = next((i for i in range(pos, len(toc)) if toc[i][1] == plain), None)
        if at is not None:
            found[toc[at][0]] = round(when, 1)
            pos = at + 1
    data = {"media": m.media[0], "topics": found,
            "slides": {s.image: round(s.time, 1) for s in m.slides if s.image and s.time is not None},
            "questions": {str(a.number): round(a.doubt.time, 1) for a in answers}}
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    return True
