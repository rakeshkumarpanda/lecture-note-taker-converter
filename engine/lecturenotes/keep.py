"""What is kept on disk so no work is done, or paid for, twice.

material.json   everything read from the inputs, with slide times and marks. Remake
                and an interrupted run start from it and do not listen again.
.ai_parts/      each finished AI answer. When a run stops early or an AI fails for
                some parts, the next run asks only for the missing ones. It is
                removed once every part is written, so a later Remake writes anew.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from dataclasses import fields
from pathlib import Path

from .model import Bookmark, Doubt, Material, Segment, Slide

MATERIAL = "material.json"
PARTS = ".ai_parts"


def write_safely(path: Path, text: str) -> None:
    """Written beside the old file and swapped in, so the file is never half written."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def save_material(m: Material, folder: Path) -> None:
    write_safely(Path(folder) / MATERIAL, json.dumps(m.to_dict(), indent=1, ensure_ascii=False))


def _items(cls, rows) -> list:
    known = {f.name for f in fields(cls)}
    return [cls(**{k: v for k, v in row.items() if k in known}) for row in rows or []]


def load_material(folder: Path) -> Material | None:
    """None for notes made before this file existed, or when it is damaged."""
    folder = Path(folder)
    try:
        d = json.loads((folder / MATERIAL).read_text(encoding="utf-8"))
        m = Material(segments=_items(Segment, d.get("segments")), slides=_items(Slide, d.get("slides")),
                     documents=[(str(n), str(t)) for n, t in d.get("documents") or []],
                     bookmarks=_items(Bookmark, d.get("bookmarks")), doubts=_items(Doubt, d.get("doubts")),
                     title_hint=d.get("title_hint") or "", warnings=list(d.get("warnings") or []),
                     tracks=list(d.get("tracks") or []), media=list(d.get("media") or []))
    except (OSError, ValueError, TypeError, AttributeError):
        return None
    # The plain transcript file wins, so a word corrected there reaches the notes.
    try:
        m.segments = _items(Segment, json.loads((folder / "transcript.json").read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    # A picture the user removed from the folder must not be asked for.
    for s in m.slides:
        if s.image and not (folder / s.image).exists():
            s.image = None
    return m


def drop_slides(m: Material, folder: Path, images: list[str]) -> None:
    """Take out slides the user does not want. Only pictures that belong to a slide are deleted."""
    unwanted = {i.replace("\\", "/") for i in images}
    for s in m.slides:
        if s.image in unwanted:
            (Path(folder) / s.image).unlink(missing_ok=True)
    m.slides = [s for s in m.slides if s.image not in unwanted]


class AnswerStore:
    """Finished AI answers, found again by the exact question."""

    def __init__(self, folder: Path):
        self.dir = Path(folder) / PARTS

    def _file(self, prompt: str) -> Path:
        return self.dir / (hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:32] + ".json")

    def get(self, prompt: str) -> tuple[str, str] | None:
        try:
            d = json.loads(self._file(prompt).read_text(encoding="utf-8"))
            return d["text"], d["ai"]
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def put(self, prompt: str, text: str, ai: str) -> None:
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            write_safely(self._file(prompt), json.dumps({"ai": ai, "text": text}, ensure_ascii=False))
        except OSError:
            pass          # a full disk must not stop the notes

    def clear(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)
