"""Run every stage: read inputs, find Q and A, split, write notes, build HTML."""
from __future__ import annotations

import csv
import json
import shutil
from pathlib import Path

from . import doubts as doubts_mod, llm
from .config import Settings
from .ingest import ingest
from .model import Doubt, fmt_time
from .notes import NotesWriter
from .progress import Progress
from .qa import find_qa
from .render import render_html
from .segment import make_sections


def run(inputs: list[str], out_dir: str | Path, settings: Settings, progress: Progress,
        vendor_dir: str | Path | None = None, backend_override: llm.Backend | None = None,
        keep_work: bool = False, doubts: list[Doubt] | None = None) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    progress.step("Reading your files and recording", 2)
    material = ingest(inputs, out, settings, progress)
    if not (material.segments or material.slides or material.documents):
        raise SystemExit("Nothing could be read from the inputs. The reasons are listed above.")

    material.doubts.extend(doubts or [])
    doubts_mod.save(material.doubts, out)

    progress.step("Finding questions and answers", 48)
    qa = find_qa(material.segments)
    sections = make_sections(material, qa, settings.max_section_chars)
    progress.info(f"Found {len(material.segments)} speech lines, {len(material.slides)} slides, "
                  f"{len(qa)} questions, {len(sections)} part{'' if len(sections) == 1 else 's'}.")

    # Save the raw material so the notes can be rebuilt without listening again.
    (out / "transcript.json").write_text(json.dumps(
        [{"start": s.start, "end": s.end, "speaker": s.speaker, "text": s.text} for s in material.segments],
        indent=1, ensure_ascii=False), encoding="utf-8")
    (out / "transcript.txt").write_text(
        "\n".join(f"[{fmt_time(s.start)}] {s.speaker}: {s.text}" for s in material.segments), encoding="utf-8")

    progress.step("Choosing the AI that writes the notes", 52)
    if backend_override is not None:
        chain = [backend_override]
    else:
        chain = llm.resolve_chain(settings, progress.info)
    if chain:
        progress.info(f"Notes will be written by {chain[0].label}.")
    else:
        progress.warn("No AI is available. The notes will hold the organised transcript, slides and questions.")
    writer = llm.FallbackWriter(chain, progress.warn)

    result = NotesWriter(writer, out, settings, progress).build(material, sections)

    progress.step("Building the notes page", 95)
    (out / "notes.md").write_text(result["markdown"], encoding="utf-8")
    html_path = render_html(result["markdown"], result["title"], out, Path(vendor_dir) if vendor_dir else None)

    if result["flashcards"]:
        # Tab separated: imports straight into Anki, Quizlet and most flashcard apps.
        with open(out / "flashcards.txt", "w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh, delimiter="\t")
            for q, a in result["flashcards"]:
                w.writerow([q, a])

    meta = {
        "title": result["title"],
        "html": str(html_path.name),
        "markdown": "notes.md",
        "flashcards": "flashcards.txt" if result["flashcards"] else None,
        "ai_used": result["ai_used"],
        "ai_parts": result["ai_parts"],
        "parts": len(sections),
        "slides": len(material.slides),
        "questions": len(qa),
        "doubts": result["doubts"],
        "doubts_answered": result["doubts_answered"],
        "duration": material.duration,
        "warnings": material.warnings,
    }
    (out / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    if not keep_work:
        shutil.rmtree(out / ".work", ignore_errors=True)
    progress.done("Notes are ready", **meta, out_dir=str(out))
    return meta
