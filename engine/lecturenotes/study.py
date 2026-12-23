"""Short study sheets made from finished notes: a summary and a cheatsheet.

Both are extra files next to the notes. The notes themselves are never changed.
The app prints them to PDF and keeps the summary within 5 pages and the cheatsheet
within 3. This module does the part that makes that possible: it holds the text
to a size that fits, whatever length the AI answers with.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from . import llm, prompts
from .config import Settings
from .notes import clean_ai_markdown, plain_english
from .render import render_html

RECAP = "Section summary"
_RECAP_HEAD = re.compile(rf"^#{{3,4}}\s+\**{RECAP}\**:?\**\s*$", re.I)


@dataclass(frozen=True)
class Kind:
    name: str
    label: str
    max_pages: int
    target: int        # size asked for, in words
    limit: int         # size never passed, in words (see `size`)
    first: tuple       # sub-headings that matter most for this sheet, best first
    subtitle: str


KINDS = {
    "summary": Kind("summary", "Summary", 5, 1500, 2000,
                    ("section summary", "key ideas", "how and why", "formulas", "questions from"),
                    "Summary of the whole lecture"),
    "cheatsheet": Kind("cheatsheet", "Cheatsheet", 3, 1300, 1800,
                       ("section summary", "formulas", "key ideas", "code", "words and side"),
                       "Cheatsheet for quick revision"),
}

# Parts of the notes that do not help a short sheet.
_SKIP_TOPICS = ("appendix", "contents", "self-test quiz", "where to go next", "concept map", "your questions")
_SKIP_PARTS = ("practice problems", "further reading", "diagrams", "related topics not covered",
               "your questions answered")


class CannotMake(RuntimeError):
    """Shown to the user as it is."""


# ------------------------------------------------------------- reading Markdown
def split_at(md: str, level: int) -> list[tuple[str, str]]:
    """Split at headings of one level. Lines inside code blocks are never headings."""
    mark = "#" * level + " "
    out: list[tuple[str, list[str]]] = [("", [])]
    fenced = False
    for line in md.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        if not fenced and line.startswith(mark):
            out.append((line[len(mark):].strip(), []))
        else:
            out[-1][1].append(line)
    return [(head, "\n".join(body).strip()) for head, body in out if head or "\n".join(body).strip()]


def recap_of(topic_body: str) -> str:
    """The section summary inside one topic, or an empty string."""
    found: list[str] | None = None
    fenced = False
    for line in topic_body.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        if not fenced and _RECAP_HEAD.match(line.strip()):
            found = []
        elif not fenced and found is not None and re.match(r"^#{1,4} ", line):
            break
        elif found is not None:
            found.append(line)
    return "\n".join(found or []).strip()


def _strip_heavy(md: str) -> str:
    """Remove pictures, diagrams and fold-out blocks, which cost space and add no words."""
    md = re.sub(r"^```mermaid.*?^```[ \t]*$", "", md, flags=re.S | re.M)
    md = re.sub(r"<details>.*?</details>", "", md, flags=re.S)
    md = re.sub(r"</?(?:details|summary)>", "", md)
    md = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", md)
    return re.sub(r"\n{3,}", "\n\n", md).strip()


def _shares(sizes: list[int], total: int) -> list[int]:
    """Divide `total` fairly: short topics keep everything, long ones share the rest."""
    given = [0] * len(sizes)
    left = total
    order = sorted(range(len(sizes)), key=lambda i: sizes[i])
    for n, i in enumerate(order):
        given[i] = min(sizes[i], left // (len(order) - n))
        left -= given[i]
    return given


def source_text(md: str, kind: Kind, limit: int | None = 60000) -> str:
    """The parts of the notes the sheet is written from. Every topic keeps a fair share,
    so the end of a long lecture is covered as well as the start. Without a limit nothing is cut."""
    topics = []
    for head, body in split_at(md, 2):
        if not head or head.lower().startswith(_SKIP_TOPICS):
            continue
        parts = [(h, b) for h, b in split_at(_strip_heavy(body), 3) if not h.lower().startswith(_SKIP_PARTS)]

        def rank(part: tuple[str, str]) -> int:
            low = part[0].lower()
            return next((i for i, want in enumerate(kind.first) if low.startswith(want)), len(kind.first))
        parts.sort(key=rank)
        text = "\n\n".join((f"### {h}\n{b}" if h else b) for h, b in parts).strip()
        if text:
            topics.append((head, text))
    sizes = [len(t) for _, t in topics]
    shares = sizes if limit is None else _shares(sizes, limit)
    return "\n\n".join(f"## {head}\n\n{text[:n]}" for (head, text), n in zip(topics, shares))


# ------------------------------------------------------------- keeping it short
def _units(body: str) -> list[str]:
    """Pieces that can be dropped one at a time: a bullet, a paragraph, a formula, a code block, a table row."""
    units: list[str] = []
    block: list[str] = []
    closing = ""
    for line in body.splitlines():
        s = line.strip()
        if closing:
            block.append(line)
            if s.endswith(closing):
                units.append("\n".join(block))
                block, closing = [], ""
            continue
        opens = "```" if s.startswith("```") else "$$" if s.startswith("$$") and (s == "$$" or not s.endswith("$$")) else ""
        starts_new = opens or not s or re.match(r"^([-*+] |\d+[.)] |\||#)", line)
        if starts_new and block:
            units.append("\n".join(block))
            block = []
        if s:
            block.append(line)
        closing = opens
    if block:
        units.append("\n".join(block))
    return units


def _unit_size(unit: str) -> int:
    """Room a piece takes on the page, counted in words of plain text."""
    s = unit.strip()
    if s.startswith("```"):
        return 8 * max(1, s.count("\n") - 1)
    if s.startswith("$$"):
        return 25 + 12 * (s.count(r"\\") + s.count(r"\frac"))
    if s.startswith("#"):
        return 14 + len(s.split())
    if s.startswith("|"):
        return 6 + len(s.replace("|", " ").split())
    # Scripts written without spaces, such as Chinese, are counted by letters.
    return 3 + max(len(s.split()), len(s) // 9)


def size(md: str) -> int:
    return sum(_unit_size(u) for u in _units(md))


def cut_to(md: str, limit: int) -> str:
    """Drop the last pieces of the longest sections until the sheet fits. Used only
    when the AI was asked twice and still wrote too much."""
    sections = []
    for head, body in split_at(md, 2):
        units = _units(body)
        sections.append([head, units, sum(map(_unit_size, units)) + (_unit_size("## " + head) if head else 0)])
    while sections and sum(s[2] for s in sections) > limit:
        longest = max(sections, key=lambda s: s[2])
        if not longest[1]:
            sections.remove(longest)
            continue
        longest[2] -= _unit_size(longest[1].pop())
        # Do not leave a heading, or the top of a table, with nothing under it.
        while longest[1] and (longest[1][-1].startswith("#") or re.match(r"^\|[\s:|-]+$", longest[1][-1].strip())):
            was_rule = longest[1][-1].strip().startswith("|")
            longest[2] -= _unit_size(longest[1].pop())
            if was_rule and longest[1]:
                longest[2] -= _unit_size(longest[1].pop())
        if not longest[1]:
            sections.remove(longest)
    out = []
    for head, units, _ in sections:
        text = f"## {head}\n\n" if head else ""
        for prev, unit in zip([""] + units, units):
            tight = all(re.match(r"^\s*([-*+] |\d+[.)] |\|)", u) for u in (prev, unit))
            text += ("" if not prev else "\n" if tight else "\n\n") + unit
        out.append(text)
    return "\n\n".join(out)


# ------------------------------------------------------------- writing
def from_notes_only(md: str, kind: Kind) -> str:
    """The sheet without any AI: put together from section summaries, formula sheet and glossary."""
    topics = split_at(md, 2)
    recaps = [f"## {h}\n\n{recap_of(b)}" for h, b in topics if h and recap_of(b)]

    def named(name: str) -> list[str]:
        return [f"## {h}\n\n{_strip_heavy(b)}" for h, b in topics if h.lower().startswith(name) and b]
    if kind.name == "summary":
        return "\n\n".join(named("overview") + recaps) if recaps else ""
    return "\n\n".join(named("formula sheet") + recaps + named("glossary"))


def _clean(text: str, folder: Path) -> str:
    return _strip_heavy(clean_ai_markdown(text, folder))


def make_sheet(folder: str | Path, kind_name: str, settings: Settings, vendor_dir: str | Path | None = None,
               backend_override: llm.Backend | None = None) -> dict:
    kind = KINDS[kind_name]
    folder = Path(folder)
    notes = folder / "notes.md"
    if not notes.exists():
        raise CannotMake("No notes were found in that folder.")
    md = notes.read_text(encoding="utf-8")
    try:
        meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta = {}
    title = meta.get("title") or "Lecture notes"

    source = source_text(md, kind)
    # A short lecture gets a short sheet.
    target = min(kind.target, max(250, size(source) // 2))
    chain = [backend_override] if backend_override is not None else llm.resolve_chain(settings)
    writer = llm.FallbackWriter(chain)
    text = writer.generate(lambda mode: llm.Request(
        prompts.sheet_prompt(kind.name, title, source, target, settings.custom_instructions), [], folder))
    text = _clean(text, folder) if text else ""
    if text and size(text) > kind.limit:
        shorter = writer.generate(lambda mode: llm.Request(prompts.shorten_prompt(text, target), [], folder))
        shorter = _clean(shorter, folder) if shorter else ""
        if shorter and size(shorter) < size(text):
            text = shorter
    by_ai = bool(text)
    if not text:
        text = from_notes_only(md, kind)
    if not text:
        raise CannotMake(f"The {kind.label.lower()} needs an AI, and none is ready. "
                         "Open Settings, connect one, then try again.")
    text = cut_to(text, kind.limit)
    if settings.plain_english_pass:
        text = plain_english(text)

    line = f"{kind.subtitle}, made on {date.today():%d %B %Y}"
    line += f", written by {' and '.join(writer.used)}" if by_ai else ", put together from your notes without AI"
    page = f"# {title}\n\n*{line}*\n\n{text}\n"
    (folder / f"{kind.name}.md").write_text(page, encoding="utf-8")
    html_path = render_html(page, f"{title}: {kind.label}", folder, Path(vendor_dir) if vendor_dir else None,
                            sheet=kind.name, lang=meta.get("lang", "en"))
    return {"kind": kind.name, "title": title, "html": html_path.name, "max_pages": kind.max_pages,
            "ai_used": writer.used if by_ai else []}
