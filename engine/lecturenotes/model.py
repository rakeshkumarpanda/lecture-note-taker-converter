"""Plain data types shared by every stage of the pipeline."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Optional


@dataclass
class Segment:
    """One stretch of speech."""
    start: float
    end: float
    text: str
    speaker: str = "Speaker"

    def stamp(self) -> str:
        return fmt_time(self.start)


@dataclass
class Slide:
    """One slide or page, either seen on screen or read from a file."""
    index: int
    image: Optional[str] = None      # path relative to the output folder
    time: Optional[float] = None     # seconds into the recording, if known
    text: str = ""                   # words on the slide (OCR or file text)
    source: str = ""                 # file it came from
    notes: str = ""                  # speaker notes, if the file had them


@dataclass
class Bookmark:
    time: float
    label: str = "Marked as important"


@dataclass
class Doubt:
    """A question the user typed while recording."""
    time: float                      # seconds into the recording when they started typing
    text: str


@dataclass
class QAPair:
    question: Segment
    answer: list[Segment] = field(default_factory=list)

    @property
    def answer_text(self) -> str:
        return " ".join(s.text for s in self.answer).strip()


@dataclass
class Material:
    """Everything collected from the inputs, before the AI sees it."""
    segments: list[Segment] = field(default_factory=list)
    slides: list[Slide] = field(default_factory=list)
    documents: list[tuple[str, str]] = field(default_factory=list)  # (name, text)
    bookmarks: list[Bookmark] = field(default_factory=list)
    doubts: list[Doubt] = field(default_factory=list)
    title_hint: str = ""
    warnings: list[str] = field(default_factory=list)
    tracks: list[dict] = field(default_factory=list)      # length and quiet gaps of each recording (coverage.py)
    media: list[dict] = field(default_factory=list)       # where the sound can be played: {"path"} or {"url"}

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def duration(self) -> float:
        return max((s.end for s in self.segments), default=0.0)


@dataclass
class Section:
    """A chunk of the lecture that the AI writes up on its own."""
    number: int
    start: Optional[float]
    end: Optional[float]
    segments: list[Segment]
    slides: list[Slide]
    documents: list[tuple[str, str]]
    qa: list[QAPair]
    bookmarks: list[Bookmark]


def fmt_time(seconds: Optional[float]) -> str:
    if seconds is None:
        return ""
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
