"""Flashcards and a quiz, written from the full notes and kept as data (study.json)."""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import prompts
from .llm import FallbackWriter, Request
from .notes import plain_english
from .progress import Progress

SAVED_AS = "study.json"
CHUNK = 24000            # characters of notes for each AI request


def chunks(bodies: list[str], size: int = CHUNK) -> list[str]:
    """The full topics, grouped so each group fits one request. Nothing is left out for length."""
    from .study import KINDS, source_text, split_at

    out: list[str] = []
    for head, text in split_at(source_text("\n\n".join(bodies), KINDS["summary"], limit=None), 2):
        pieces, current = [], ""
        for para in text.split("\n\n"):
            if current and len(current) + len(para) > size:
                pieces.append(current)
                current = ""
            current += ("\n\n" if current else "") + para
        pieces.append(current)
        for piece in pieces:
            block = f"## {head}\n\n{piece}"
            if out and len(out[-1]) + len(block) <= size:
                out[-1] += "\n\n" + block
            else:
                out.append(block)
    return out


_BLOCK = re.compile(r"^[ \t*#]*={2,}[ \t]*(CARD|QUIZ)[ \t]*=*[ \t*]*$", re.M | re.I)
_FIELD = re.compile(r"^[ \t*]*(TOPIC|Q|A|B|C|D|ANSWER|WHY)[ \t*]*[:.)][ \t*]*(.*)$")


def _fields(block: str, names: tuple[str, ...]) -> dict[str, str]:
    out: dict[str, str] = {}
    key = ""
    for line in block.strip().splitlines():
        m = _FIELD.match(line)
        if m and m.group(1) in names and m.group(1) not in out:
            key = m.group(1)
            out[key] = m.group(2).strip()
        elif key:
            out[key] = (out[key] + "\n" + line).strip()
    return out


def parse(text: str) -> tuple[list[dict], list[dict]]:
    """(cards, quiz) from the AI's reply. An entry with a missing piece is left out."""
    cards, quiz = [], []
    pieces = _BLOCK.split(text or "")
    for kind, block in zip(pieces[1::2], pieces[2::2]):
        card = kind.upper() == "CARD"
        f = _fields(block, ("TOPIC", "Q", "A") if card else ("TOPIC", "Q", "A", "B", "C", "D", "ANSWER", "WHY"))
        topic = f.get("TOPIC", "").lstrip("# ")
        if card:
            if f.get("Q") and f.get("A"):
                cards.append({"topic": topic, "q": f["Q"], "a": f["A"]})
            continue
        options = [f[k] for k in "ABCD" if f.get(k)]
        letter = re.match(r"\W*([A-D])\b", f.get("ANSWER", ""), re.I)
        right = f.get(letter.group(1).upper()) if letter else None
        if f.get("Q") and right and len(options) >= 2 and len(set(options)) == len(options):
            quiz.append({"topic": topic, "q": f["Q"], "options": options, "answer": options.index(right),
                         "why": f.get("WHY", "")})
    return cards, quiz


def make(writer: FallbackWriter, bodies: list[str], out_dir: Path, settings, progress: Progress) -> tuple[list[dict], list[dict]]:
    cards: list[dict] = []
    quiz: list[dict] = []
    groups = chunks(bodies)
    for i, notes in enumerate(groups):
        progress.step("Making flashcards and a quiz" + (f" ({i + 1} of {len(groups)})" if len(groups) > 1 else ""),
                      89 + 5 * i / len(groups))
        prompt = prompts.study_prompt(notes, cards=min(14, max(4, len(notes) // 900)),
                                      quiz=min(8, max(3, len(notes) // 1800)))
        got = parse(writer.generate(lambda mode: Request(prompt, [], Path(out_dir))) or "")
        cards += got[0]
        quiz += got[1]
    if settings.plain_english_pass:
        for item in cards + quiz:
            for k, v in item.items():
                if isinstance(v, str):
                    item[k] = plain_english(v)
            if "options" in item:
                item["options"] = [plain_english(o) for o in item["options"]]
    return (cards if settings.include_flashcards else []), quiz


def quiz_markdown(quiz: list[dict]) -> str:
    if not quiz:
        return ""
    out = ["## Self-test quiz", ""]
    for n, item in enumerate(quiz, start=1):
        out += [f"**Question {n}.** {item['q']}", ""]
        out += [f"- {'ABCD'[i]}) " + " ".join(o.split()) for i, o in enumerate(item["options"])]
        out += ["", "<details><summary>Show answer</summary>", "",
                f"**{'ABCD'[item['answer']]}) {' '.join(item['options'][item['answer']].split())}**"
                + (f"\n\n{item['why']}" if item["why"] else ""), "", "</details>", ""]
    return "\n".join(out).strip()


def save(title: str, language: str, cards: list[dict], quiz: list[dict], out_dir: Path) -> str | None:
    path = Path(out_dir) / SAVED_AS
    path.unlink(missing_ok=True)
    if not (cards or quiz):
        return None
    path.write_text(json.dumps({"title": title, "language": language, "cards": cards, "quiz": quiz},
                               indent=1, ensure_ascii=False), encoding="utf-8")
    return SAVED_AS


def flashcard_lines(cards: list[dict]) -> str:
    """Tab separated: imports straight into Anki, Quizlet and most flashcard apps."""
    return "".join("\t".join(" ".join(c[k].split()) for k in ("q", "a")) + "\n" for c in cards)
