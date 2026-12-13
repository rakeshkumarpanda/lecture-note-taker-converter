"""Split the lecture into sections small enough for one AI request each."""
from __future__ import annotations

from .model import Material, QAPair, Section, Segment, Slide


def _chars(segs: list[Segment]) -> int:
    return sum(len(s.text) + 1 for s in segs)


def make_sections(m: Material, qa: list[QAPair], max_chars: int = 14000) -> list[Section]:
    timed_slides = [s for s in m.slides if s.time is not None]
    file_slides = [s for s in m.slides if s.time is None]
    segs = m.segments
    if not segs:
        # No speech (for example a muted call): every slide is handled like a file slide.
        file_slides, timed_slides = sorted(m.slides, key=lambda s: (s.time or 0, s.index)), []

    # Time cut points: slide changes when we have them, else fixed windows.
    cuts: list[float] = []
    if segs:
        if timed_slides:
            cuts = sorted({s.time for s in timed_slides if s.time is not None})
        groups: list[list[Segment]] = []
        current: list[Segment] = []
        cut_iter = iter(cuts[1:] + [float("inf")])
        next_cut = next(cut_iter, float("inf"))
        for seg in segs:
            while seg.start >= next_cut:
                # A slide changed. Close the group only when it is big enough.
                if _chars(current) > max_chars * 0.45:
                    groups.append(current)
                    current = []
                next_cut = next(cut_iter, float("inf"))
            if current and _chars(current) + len(seg.text) > max_chars:
                groups.append(current)
                current = []
            current.append(seg)
        if current:
            groups.append(current)
    else:
        groups = []

    sections: list[Section] = []
    used_slides: set[int] = set()
    starts = [0.0] + [g[0].start for g in groups[1:]]
    for n, g in enumerate(groups, start=1):
        lo = starts[n - 1]
        hi = starts[n] if n < len(groups) else float("inf")
        sl = [s for s in timed_slides if s.time is not None and lo <= s.time < hi]
        used_slides.update(s.index for s in sl)
        q = [p for p in qa if lo <= p.question.start < hi]
        b = [bm for bm in m.bookmarks if lo <= bm.time < hi]
        sections.append(Section(n, g[0].start, g[-1].end, g, sl, [], q, b))

    # Slides seen on screen after the talk ended
    leftover = [s for s in timed_slides if s.index not in used_slides]
    if leftover and sections:
        sections[-1].slides.extend(leftover)

    # Slides and documents from files: spread across sections by position, or make their own.
    if file_slides or m.documents:
        if not sections:
            # No speech at all. Build sections from slides and documents alone.
            chunk: list[Slide] = []
            size = 0
            for s in file_slides:
                if chunk and size + len(s.text) + len(s.notes) > max_chars:
                    sections.append(Section(len(sections) + 1, None, None, [], chunk, [], [], []))
                    chunk, size = [], 0
                chunk.append(s)
                size += len(s.text) + len(s.notes) + 200
            if chunk:
                sections.append(Section(len(sections) + 1, None, None, [], chunk, [], [], []))
            for name, text in m.documents:
                for k in range(0, max(1, len(text)), max_chars):
                    part = text[k:k + max_chars]
                    if part.strip():
                        sections.append(Section(len(sections) + 1, None, None, [], [], [(name, part)], [], []))
        else:
            # Speech exists: hand the deck out in order so each section sees its slides.
            per = max(1, -(-len(file_slides) // len(sections))) if file_slides else 0
            for i, sec in enumerate(sections):
                sec.slides.extend(file_slides[i * per:(i + 1) * per])
            budget = max_chars // 2
            for name, text in m.documents:
                per_doc = max(1, -(-len(text) // len(sections)))
                for i, sec in enumerate(sections):
                    part = text[i * per_doc:(i + 1) * per_doc][:budget]
                    if part.strip():
                        sec.documents.append((name, part))

    for sec in sections:
        sec.slides.sort(key=lambda s: (s.time if s.time is not None else 1e12, s.index))
    return sections
