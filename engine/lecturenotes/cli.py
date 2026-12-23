"""Command line entry point.

Examples:
  lecturenotes process lecture.mp4 slides.pdf -o notes_out
  lecturenotes process ~/LectureNotes/recordings/2026-12-13_1030 -o out --json
  lecturenotes rebuild notes_out              # write the notes again from the saved transcript
  lecturenotes slides notes_out               # make animated PowerPoint slides from finished notes
  lecturenotes doctor                         # show which parts are installed
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from . import __version__, llm, transcribe
from .config import Settings
from .progress import Progress


def _settings(args) -> Settings:
    return Settings.load(args.settings, backend=args.backend, depth=args.depth, whisper_model=args.whisper_model,
                         language=args.language, notes_language=args.notes_language, ffmpeg=args.ffmpeg)


def cmd_process(args) -> int:
    from .pipeline import run

    s = _settings(args)
    prog = Progress(json_mode=args.json)
    try:
        run(args.inputs, args.out, s, prog, vendor_dir=args.vendor, keep_work=args.keep_work, title=args.title or "",
            check_slides=args.check_slides)
    except SystemExit as exc:
        prog.error(str(exc))
        return 2
    except Exception as exc:  # pragma: no cover - reported to the app
        prog.error(f"{type(exc).__name__}: {exc}")
        return 1
    return 0


def cmd_rebuild(args) -> int:
    """Write the notes again from the transcript and slides already saved in a notes folder."""
    from . import doubts, keep
    from .pipeline import run

    out = Path(args.folder)
    s = _settings(args)
    prog = Progress(json_mode=args.json)
    try:
        meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta = {}
    old_title = meta.get("title") or ""
    if old_title == "Lecture notes":     # the stand-in used when no AI could name the lecture
        old_title = ""
    material = keep.load_material(out)
    if material:
        material.doubts = doubts.load(out)
        keep.drop_slides(material, out, args.without_slide)
        try:
            run([], out, s, prog, vendor_dir=args.vendor, material=material, title=old_title)
        except Exception as exc:
            prog.error(f"{type(exc).__name__}: {exc}")
            return 1
        return 0

    # Notes made by an older version of the app.
    inputs = [str(out / "transcript.json")] if (out / "transcript.json").exists() else []
    slides = sorted([*(out / "assets").glob("slide_*.*"), *(out / "assets").glob("board_*.*")]) if (out / "assets").exists() else []
    tmp = out / ".rebuild_inputs"
    tmp.mkdir(exist_ok=True)
    for p in slides:
        shutil.copyfile(p, tmp / p.name)
    inputs += [str(tmp / p.name) for p in slides]
    try:
        shutil.rmtree(out / "assets", ignore_errors=True)
        run(inputs, out, s, prog, vendor_dir=args.vendor, doubts=doubts.load(out), title=old_title)
    except Exception as exc:
        prog.error(f"{type(exc).__name__}: {exc}")
        return 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


def cmd_course(args) -> int:
    """Make one revision guide, formula sheet and mixed test from several notes folders."""
    from .course import CannotMake, make_course

    prog = Progress(json_mode=args.json)
    try:
        make_course(args.name, args.folders, args.out, _settings(args), prog, vendor_dir=args.vendor)
    except CannotMake as exc:
        prog.error(str(exc))
        return 2
    except Exception as exc:  # pragma: no cover - reported to the app
        prog.error(f"{type(exc).__name__}: {exc}")
        return 1
    return 0


def cmd_slides(args) -> int:
    """Make animated teaching slides (PowerPoint) from a finished notes folder."""
    from .deck import make_deck

    prog = Progress(json_mode=args.json)
    try:
        make_deck(args.folder, _settings(args), prog)
    except SystemExit as exc:
        prog.error(str(exc))
        return 2
    except Exception as exc:  # pragma: no cover - reported to the app
        prog.error(f"{type(exc).__name__}: {exc}")
        return 1
    return 0


def cmd_ask(args) -> int:
    """Answer a question about a finished set of notes, using the same AI order."""
    from . import prompts

    folder = Path(args.folder)
    notes = (folder / "notes.md").read_text(encoding="utf-8") if (folder / "notes.md").exists() else ""
    transcript = (folder / "transcript.txt").read_text(encoding="utf-8") if (folder / "transcript.txt").exists() else ""
    if not notes:
        print(json.dumps({"type": "error", "message": "No notes found in that folder."}) if args.json
              else "No notes found in that folder.")
        return 2
    s = _settings(args)
    chain = llm.resolve_chain(s)
    writer = llm.FallbackWriter(chain)
    answer = writer.generate(lambda mode: llm.Request(prompts.ask_prompt(args.question, notes, transcript), [], folder))
    if not answer:
        msg = ("No AI on this computer is ready to answer. Set up the free local AI in Settings." if s.local_only
               else "No AI is available to answer. Open Settings and connect one.")
        print(json.dumps({"type": "error", "message": msg}) if args.json else msg)
        return 3
    with open(folder / "questions_and_answers.md", "a", encoding="utf-8") as fh:
        fh.write(f"\n\n## Q: {args.question}\n\n{answer.strip()}\n")
    if args.json:
        print(json.dumps({"type": "answer", "markdown": answer, "ai_used": writer.used}))
    else:
        print(answer)
    return 0


def cmd_sheet(args) -> int:
    """Write the summary or the cheatsheet for a finished set of notes."""
    from .study import CannotMake, make_sheet

    try:
        res = make_sheet(args.folder, args.kind, _settings(args), vendor_dir=args.vendor)
    except (CannotMake, OSError) as exc:
        print(json.dumps({"type": "error", "message": str(exc)}) if args.json else str(exc))
        return 2
    print(json.dumps({"type": "sheet", **res}) if args.json else str(Path(args.folder) / res["html"]))
    return 0


def cmd_quiz(args) -> int:
    """Write the quiz of finished notes, or of a course, as a file for another program."""
    from .quizfile import export
    from .study import CannotMake

    try:
        name = export(args.folder, args.format)
    except (CannotMake, OSError) as exc:
        print(json.dumps({"type": "error", "message": str(exc)}) if args.json else str(exc))
        return 2
    print(json.dumps({"type": "quiz", "file": name}) if args.json else str(Path(args.folder) / name))
    return 0


def cmd_doctor(args) -> int:
    from . import media, ocr

    s = Settings.load(args.settings)
    report = {"version": __version__}
    try:
        report["ffmpeg"] = media.find_ffmpeg(s.ffmpeg)
    except Exception as exc:
        report["ffmpeg"] = f"missing: {exc}"
    report["speech_to_text"] = "ready" if transcribe.whisper_available() else "missing (pip install faster-whisper)"
    report["ocr"] = "ready" if ocr.ocr_available() else "not installed (optional)"
    report["libreoffice"] = shutil.which("soffice") or "not installed (optional, for PowerPoint pictures)"
    try:
        import yt_dlp  # noqa: F401

        report["yt_dlp"] = "ready"
    except ImportError:
        report["yt_dlp"] = "not installed (pip install yt-dlp)"
    ais = {}
    for name in ("claude-code", "chatgpt", "gemini", "ollama", "anthropic-api"):
        be = llm.BACKENDS[name](s)
        ok, why = (False, "not used, because only this computer may be used") if s.local_only and not be.on_this_computer else be.available()
        ais[name] = {"ready": ok, "detail": why, "label": be.label}
    report["ai"] = ais
    if args.json:
        print(json.dumps(report))
    else:
        for k, v in report.items():
            if k == "ai":
                for n, d in v.items():
                    print(f"{n:14s} {'ready' if d['ready'] else 'no':6s} {d['detail']}")
            else:
                print(f"{k:14s} {v}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="lecturenotes", description="Turn lectures into deep study notes.")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--settings", help="JSON settings file")
        p.add_argument("--backend", choices=["auto", "claude-code", "chatgpt", "gemini", "ollama", "anthropic-api",
                                             "none", "mock"])
        p.add_argument("--depth", choices=["quick", "standard", "deep"])
        p.add_argument("--whisper-model", dest="whisper_model")
        p.add_argument("--language", help="spoken language code, for example en or hi; empty = detect")
        p.add_argument("--notes-language", dest="notes_language", help="language to write the notes in")
        p.add_argument("--ffmpeg")
        p.add_argument("--vendor", help="folder with katex/ and mermaid.min.js for offline pages")
        p.add_argument("--json", action="store_true", help="print progress as JSON lines")

    p = sub.add_parser("process", help="make notes from files, links or a recording folder")
    p.add_argument("inputs", nargs="+")
    p.add_argument("-o", "--out", required=True)
    p.add_argument("--keep-work", action="store_true")
    p.add_argument("--title", help="name of the lecture; empty = from the inputs, or chosen by the AI")
    p.add_argument("--check-slides", action="store_true",
                   help="stop when the slides of a video are found, so bad ones can be left out with rebuild")
    common(p)
    p.set_defaults(func=cmd_process)

    p = sub.add_parser("rebuild", help="write the notes again from a finished notes folder")
    p.add_argument("folder")
    p.add_argument("--without-slide", action="append", default=[], metavar="IMAGE",
                   help="leave out this slide and delete its picture, for example assets/slide_003.jpg")
    common(p)
    p.set_defaults(func=cmd_rebuild)

    p = sub.add_parser("course", help="make one revision guide and mixed test from several notes folders")
    p.add_argument("folders", nargs="+", help="finished notes folders, in the order of the course")
    p.add_argument("-o", "--out", required=True)
    p.add_argument("--name", required=True)
    common(p)
    p.set_defaults(func=cmd_course)

    p = sub.add_parser("slides", help="make animated PowerPoint slides from a finished notes folder")
    p.add_argument("folder")
    common(p)
    p.set_defaults(func=cmd_slides)

    p = sub.add_parser("ask", help="ask a question about finished notes")
    p.add_argument("folder")
    p.add_argument("question")
    common(p)
    p.set_defaults(func=cmd_ask)

    p = sub.add_parser("sheet", help="write a short summary or a cheatsheet from finished notes")
    p.add_argument("folder")
    p.add_argument("kind", choices=["summary", "cheatsheet"])
    common(p)
    p.set_defaults(func=cmd_sheet)

    p = sub.add_parser("quiz", help="write the quiz as a file for Moodle, Canvas or a spreadsheet")
    p.add_argument("folder")
    p.add_argument("--format", choices=["gift", "csv", "qti"], default="gift")
    common(p)
    p.set_defaults(func=cmd_quiz)

    p = sub.add_parser("doctor", help="check which parts are installed")
    p.add_argument("--settings")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser("speech-on-card")      # started by transcribe.py, not by people
    p.add_argument("job")
    p.set_defaults(func=lambda a: transcribe.speech_on_card(a.job))

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
