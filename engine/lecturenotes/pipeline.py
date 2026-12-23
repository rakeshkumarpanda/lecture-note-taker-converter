"""Run every stage: read inputs, find Q and A, split, write notes, build HTML."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from . import captions, cards, coverage, doubts as doubts_mod, keep, llm, phone
from .config import Settings
from .ingest import ingest
from .lang import language_tag
from .model import Doubt, Material, fmt_time
from .moments import save_moments
from .notes import NotesWriter
from .progress import Progress
from .qa import find_qa
from .render import render_html
from .segment import make_sections


def run(inputs: list[str], out_dir: str | Path, settings: Settings, progress: Progress,
        vendor_dir: str | Path | None = None, backend_override: llm.Backend | None = None,
        keep_work: bool = False, doubts: list[Doubt] | None = None, material: Material | None = None,
        title: str = "", check_slides: bool = False) -> dict:
    """Makes the notes. With `material` nothing is read or listened to again.
    `title` is used when the inputs have none, in place of a new one from the AI.
    With `check_slides` it stops once the inputs are read, when slides were seen in a video,
    so the user can take out bad ones. "rebuild" then writes the notes."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    if material is None:
        progress.step("Reading your files and recording", 2)
        material = ingest(inputs, out, settings, progress)
        material.title_hint = title or material.title_hint
    if not (material.segments or material.slides or material.documents):
        raise SystemExit("Nothing could be read from the inputs. The reasons are listed above.")

    material.doubts.extend(doubts or [])
    doubts_mod.save(material.doubts, out)
    keep.save_material(material, out)
    seen = sum(1 for s in material.slides if s.image and s.time is not None)
    if check_slides and seen:
        waiting = {"check_slides": seen}
        progress.done("The slides are ready to check", **waiting, out_dir=str(out))
        return waiting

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
    subtitles = captions.write_captions(material.segments, out)

    progress.step("Choosing the AI that writes the notes", 52)
    if backend_override is not None:
        chain = [backend_override]
    else:
        chain = llm.resolve_chain(settings, progress.info)
    if chain:
        progress.info(f"Notes will be written by {chain[0].label}.")
    else:
        progress.warn("No AI is available. The notes will hold the organised transcript, slides and questions.")
    answers = keep.AnswerStore(out)
    writer = llm.FallbackWriter(chain, progress.warn, answers)

    result = NotesWriter(writer, out, settings, progress).build(material, sections, title)

    progress.step("Building the notes page", 95)
    if writer.reused:
        progress.info(f"{writer.reused} finished AI answer{' was' if writer.reused == 1 else 's were'} kept from the last try.")
    lang = language_tag(settings.notes_language)
    (out / "notes.md").write_text(result["markdown"], encoding="utf-8")
    html_path = render_html(result["markdown"], result["title"], out, Path(vendor_dir) if vendor_dir else None, lang=lang)
    save_moments(material, sections, result["bodies"], result["answers"], result["markdown"], out)

    if result["flashcards"]:
        (out / "flashcards.txt").write_text(cards.flashcard_lines(result["flashcards"]), encoding="utf-8")
    else:
        (out / "flashcards.txt").unlink(missing_ok=True)
    study = cards.save(result["title"], lang, result["flashcards"], result["quiz"], out)
    pack = phone.make_phone_pack(result["title"], phone.summary_markdown(result["markdown"]), result["flashcards"], result["quiz"], out, lang)

    meta = {
        "title": result["title"],
        "html": str(html_path.name),
        "markdown": "notes.md",
        "flashcards": "flashcards.txt" if result["flashcards"] else None,
        "study": study,
        "phone": pack,
        "subtitles": subtitles,
        "lang": lang,
        "receipt": coverage.receipt(material.tracks, len(sections), result["failed_parts"] if chain or writer.used else []),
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
    if not writer.failed:
        answers.clear()
    if not keep_work:
        shutil.rmtree(out / ".work", ignore_errors=True)
    progress.done("Notes are ready", **meta, out_dir=str(out))
    return meta
