"""One course made of many lectures: a revision guide, one formula sheet and one mixed test.

It is built from what each lecture already has: the section summaries, the formula sheet and
study.json. The full notes are not sent to the AI, so a long course fits in one request. Every
item names its lecture, and the page says which lectures could not be used and why.
"""
from __future__ import annotations

import json
import random
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from . import cards as cards_mod, llm, phone, prompts
from .config import Settings
from .keep import write_safely
from .notes import clean_ai_markdown, plain_english
from .progress import Progress
from .render import render_html
from .study import CannotMake, _shares, _units, recap_of, split_at

SOURCE_LIMIT = 60000      # characters of section summaries for the one AI request
TEST_LENGTH = 40          # questions in the mixed test
_MATH = re.compile(r"\$\$(.+?)\$\$|\$([^$\n]+)\$", re.S)


@dataclass
class Lecture:
    number: int
    title: str
    recaps: list[tuple[str, str]] = field(default_factory=list)      # (topic, section summary)
    formulas: str = ""
    cards: list[dict] = field(default_factory=list)
    quiz: list[dict] = field(default_factory=list)
    lang: str = ""
    problem: str = ""

    @property
    def name(self) -> str:
        return f"Lecture {self.number}: {self.title}"


def _json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def read_lecture(folder: Path, number: int) -> Lecture:
    meta = _json(folder / "meta.json")
    lec = Lecture(number, meta.get("title") or folder.name, lang=meta.get("lang") or "")
    try:
        md = (folder / "notes.md").read_text(encoding="utf-8")
    except OSError:
        lec.problem = "Its notes were not found."
        return lec
    for head, body in split_at(md, 2):
        if head.lower().startswith("formula sheet"):
            lec.formulas = body
        elif recap_of(body):
            lec.recaps.append((head, recap_of(body)))
    study = _json(folder / cards_mod.SAVED_AS)
    lec.cards, lec.quiz = study.get("cards") or [], study.get("quiz") or []
    if not lec.recaps:
        lec.problem = "Its notes have no section summaries. Press Remake on it in My notes, then make this guide again."
    return lec


# ------------------------------------------------------------- one formula sheet
_RULE = re.compile(r"^\|[\s:|-]+$")


def _entries(sheet: str) -> list[str]:
    """One entry for each formula with its meaning, whichever way the sheet was laid out."""
    units = _units(sheet)
    shown = [u.lstrip().startswith("$$") for u in units]
    if any(shown):
        # Formulas stand on their own lines, each with its meaning before or after it.
        titled = all(i and units[i - 1].startswith("#") for i, s in enumerate(shown) if s)
        pairs = [("**" + u.lstrip("# ") + "**" if u.startswith("#") else u, s) for u, s in zip(units, shown)
                 if titled or not u.startswith("#")]
        formula_first = pairs[0][1]
        out: list[str] = []
        for i, (unit, is_formula) in enumerate(pairs):
            if formula_first:
                starts = is_formula
            else:
                starts = not is_formula and i + 1 < len(pairs) and pairs[i + 1][1]
            if starts or not out:
                out.append(unit)
            else:
                out[-1] += "\n\n" + unit
        return out
    out = []
    for i, unit in enumerate(units):
        unit = unit.strip()
        if unit.startswith("#") or _RULE.match(unit) or (i + 1 < len(units) and _RULE.match(units[i + 1].strip())):
            continue            # headings, and the top of a table
        if unit.startswith("|"):
            unit = "- " + ": ".join(c.strip() for c in re.split(r"(?<!\\)\|", unit.strip("|")) if c.strip())
        out.append(re.sub(r"^([*+]|\d+[.)]) ", "- ", unit))
    return out


def _formula_key(entry: str) -> str:
    """The first formula in an entry with its layout taken away. The same rule in two lectures gives the same key."""
    m = _MATH.search(entry)
    found = (m.group(1) or m.group(2)) if m else ""
    found = re.sub(r"\\[dt]frac(?![a-zA-Z])", r"\\frac", found)
    found = re.sub(r"\\(left|right|quad|qquad|displaystyle)(?![a-zA-Z])|\\[,;!]", "", found)
    found = re.sub(r"[\s{}.]", "", found)
    # A lone symbol can mean something else in the next lecture, so its words count too.
    return found if len(found) > 4 else " ".join(entry.lower().split())


def formula_sheet(lectures: list[Lecture]) -> str:
    """Every formula once, under the lecture that had it first."""
    first: dict[str, tuple[Lecture, list[int]]] = {}
    mine: dict[int, list[tuple[str, list[int]]]] = {}
    for lec in lectures:
        for entry in _entries(lec.formulas):
            owner, also = first.setdefault(_formula_key(entry), (lec, []))
            if owner is not lec:
                also += [lec.number] if lec.number not in also else []
            elif not any(kept is also for _, kept in mine.get(lec.number, [])):
                mine.setdefault(lec.number, []).append((entry, also))
    out = []
    for lec in lectures:
        if lec.number in mine:
            out.append(f"### {lec.name}")
            out += [entry + (f"\n\n*Also in {_lecture_list(also)}.*" if also else "") for entry, also in mine[lec.number]]
    return "\n\n".join(out)


def _lecture_list(numbers: list[int]) -> str:
    if len(numbers) == 1:
        return f"Lecture {numbers[0]}"
    return "Lectures " + ", ".join(map(str, numbers[:-1])) + f" and {numbers[-1]}"


# ------------------------------------------------------------- one mixed test
def _named(lec: Lecture, item: dict) -> dict:
    return {**item, "topic": f"{lec.name}. {item['topic']}" if item.get("topic") else lec.name}


def mixed_test(lectures: list[Lecture], length: int = TEST_LENGTH) -> list[dict]:
    """Questions from every lecture, a fair number from each, in a mixed order that stays the same for the same course."""
    pick = random.Random("|".join(lec.title for lec in lectures))
    test = []
    for lec, n in zip(lectures, _shares([len(lec.quiz) for lec in lectures], length)):
        test += [_named(lec, q) for q in pick.sample(lec.quiz, n)]
    pick.shuffle(test)
    return test


# ------------------------------------------------------------- the page
def source_for_ai(lectures: list[Lecture], limit: int = SOURCE_LIMIT) -> str:
    texts = ["\n\n".join(f"### {topic}\n{recap}" for topic, recap in lec.recaps) for lec in lectures]
    return "\n\n".join(f"## {lec.name}\n\n{text[:n]}" for lec, text, n in
                       zip(lectures, texts, _shares([len(t) for t in texts], limit)))


def _drop_wrong_numbers(text: str, known: set[int]) -> str:
    """A bracket that names a lecture the course does not have is taken out."""
    def check(m: re.Match) -> str:
        return m.group(0) if set(map(int, re.findall(r"\d+", m.group(0)))) <= known else ""
    return re.sub(r" ?\((?:in |see )?Lectures? [\d, and]+\)", check, text)


def make_course(name: str, folders: list[str | Path], out_dir: str | Path, settings: Settings, progress: Progress,
                vendor_dir: str | Path | None = None, backend_override: llm.Backend | None = None) -> dict:
    out = Path(out_dir)
    progress.step("Reading the lectures", 5)
    everything = [read_lecture(Path(f), i + 1) for i, f in enumerate(folders)]
    used = [lec for lec in everything if not lec.problem]
    if not used:
        raise CannotMake("None of these lectures has section summaries yet. Press Remake on them in My notes first. "
                         "An AI must be connected for that.")
    for lec in everything:
        if lec.problem:
            progress.warn(f"{lec.name} is not in the guide. {lec.problem}")

    progress.step("Choosing the AI that writes the guide", 10)
    chain = [backend_override] if backend_override is not None else llm.resolve_chain(settings, progress.info)
    writer = llm.FallbackWriter(chain, progress.warn)
    progress.step("Writing how the lectures fit together", 20)
    prompt = prompts.course_prompt(name, source_for_ai(used), settings.notes_language, settings.custom_instructions)
    guide = writer.generate(lambda mode: llm.Request(prompt, [], out)) or ""
    guide = _drop_wrong_numbers(clean_ai_markdown(guide, out), {lec.number for lec in used}) if guide else ""

    progress.step("Putting the course together", 85)
    test = mixed_test(used)
    cards = [_named(lec, c) for lec in used for c in lec.cards]
    lang = Counter(lec.lang for lec in used).most_common(1)[0][0]
    line = f"Revision guide for {len(used)} lecture{'' if len(used) == 1 else 's'}, made on {date.today():%d %B %Y}"
    line += f", written by {' and '.join(writer.used)}" if guide else ", put together from your notes without AI"
    page = [f"# {name}", f"*{line}*", "## Lectures in this guide", "\n".join(_included(everything))]
    summary = [guide] if guide else []
    for lec in used:
        summary.append(f"## {lec.name}")
        summary += [f"### {topic}\n\n{recap}" for topic, recap in lec.recaps]
    formulas = formula_sheet(used)
    if formulas:
        summary += ["## Formula sheet", formulas]
    page += summary
    if test:
        shown = [{**q, "q": f"{q['q']}\n\n*{q['topic']}*"} for q in test]
        page.append(cards_mod.quiz_markdown(shown).replace("## Self-test quiz", "## Mixed test", 1))
    md = "\n\n".join(page) + "\n"
    if settings.plain_english_pass:
        md = plain_english(md)

    write_safely(out / "notes.md", md)
    html_path = render_html(md, name, out, Path(vendor_dir) if vendor_dir else None, lang=lang)
    (out / "flashcards.txt").write_text(cards_mod.flashcard_lines(cards), encoding="utf-8")
    study = cards_mod.save(name, lang, cards, test, out)
    meta = {
        "title": name, "html": html_path.name, "lang": lang, "study": study,
        "phone": phone.make_phone_pack(name, "\n\n".join(summary), cards, test, out, lang),
        "flashcards": "flashcards.txt" if cards else None,
        "ai_used": writer.used if guide else [], "questions": len(test),
        "lectures": [{"title": lec.title, "problem": lec.problem, "quiz": len(lec.quiz)} for lec in everything],
    }
    (out / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    progress.done("The course is ready", **meta, out_dir=str(out))
    return meta


def _included(lectures: list[Lecture]) -> list[str]:
    rows = ["| Lecture | In this guide |", "| --- | --- |"]
    for lec in lectures:
        title = lec.name.replace("|", "\\|")
        what = lec.problem and f"No. {lec.problem}"
        rows.append(f"| {title} | " + (what or f"{len(lec.recaps)} topic{'' if len(lec.recaps) == 1 else 's'}, "
                    + (f"{len(lec.quiz)} questions to draw from" if lec.quiz else "no quiz")) + " |")
    return rows
