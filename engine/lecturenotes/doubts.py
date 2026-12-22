"""Questions the user typed while recording ("doubts"), answered inside the notes.

Each question carries the time the user started typing it, so it can be tied to
what was being taught at that moment. After the notes of every part are written,
the AI answers each question, names the topic it belongs to, and says whether the
lecture itself covered it. The answer goes under that topic, and a list near the
top of the notes links to every answer.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .llm import FallbackWriter, Request
from .model import Doubt, Material, Section, fmt_time
from .prompts import PLAIN_ENGLISH, ROLE

SAVED_AS = "my_questions.json"
BATCH = 4                    # questions per AI request, so each one gets a full answer
OWN_NOTES_CHARS = 12000
LECTURE_CHARS = 36000
AROUND_SECONDS = 60.0        # how much speech to show around a question when no AI can answer

LABELS = {
    "yes": "**Covered in the lecture.**",
    "partly": "**Partly covered in the lecture.** The parts marked \"Beyond the lecture\" come from the AI's own "
              "knowledge, so check them with your teacher or a textbook.",
    "no": "**Not covered in the lecture.** This answer comes from the AI's own knowledge, so check it with your "
          "teacher or a textbook.",
}
SHORT_LABELS = {"yes": "covered in the lecture", "partly": "partly covered in the lecture",
                "no": "not covered in the lecture", "": "not answered yet"}


@dataclass
class Answer:
    number: int              # position in the user's own list, from 1
    doubt: Doubt
    section: int             # index of the part it is placed in
    topic: str = ""          # the "## " heading it is placed under
    covered: str = ""        # yes, partly, no, or empty when no AI answered
    text: str = ""


# ------------------------------------------------------------- load and save
def parse(items) -> list[Doubt]:
    """Reads the saved list. A damaged entry is left out and the rest are kept."""
    out: list[Doubt] = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        text = " ".join(str(it.get("text") or "").split())
        try:
            when = max(0.0, float(it.get("time") or 0))
        except (TypeError, ValueError):
            when = 0.0
        if text:
            out.append(Doubt(when, text))
    return sorted(out, key=lambda d: d.time)


def save(doubts: list[Doubt], out_dir: Path) -> None:
    """Kept next to the notes, so Remake answers the questions again."""
    if doubts:
        (Path(out_dir) / SAVED_AS).write_text(
            json.dumps([{"time": d.time, "text": d.text} for d in doubts], indent=1, ensure_ascii=False),
            encoding="utf-8")


def load(folder: Path) -> list[Doubt]:
    path = Path(folder) / SAVED_AS
    try:
        return parse(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return []


# ------------------------------------------------------------- Markdown helpers
_KEEP = re.compile(r"(\$\$.*?\$\$|\$[^$\n]+\$|`[^`\n]+`)", re.S)


def escape(text: str) -> str:
    """The user's words as Markdown, so signs such as < or * show as typed. Maths and code are kept."""
    pieces = _KEEP.split(text)
    return "".join(p if i % 2 else re.sub(r"([\\`*_\[\]<>#|~&$])", r"\\\1", p) for i, p in enumerate(pieces))


def _outside_fences(md: str):
    """Yields (line number, line) for lines that are not inside a code block."""
    fence = ""
    for i, line in enumerate(md.split("\n")):
        m = re.match(r"^\s*(`{3,}|~{3,})", line)
        if m and not fence:
            fence = m.group(1)
        elif m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence):
            fence = ""
        elif not fence:
            yield i, line


def topics(md: str) -> list[str]:
    return [line[3:].strip() for _, line in _outside_fences(md) if line.startswith("## ")]


def _key(heading: str) -> str:
    return re.sub(r"[\W_]+", " ", heading).strip().lower()


def insert_under(md: str, topic: str, block: str) -> str:
    """Puts block at the end of the given topic, or at the end of the part when it is not found.

    A closing "### Section summary" stays last, so the block goes in front of it.
    """
    lines = md.split("\n")
    heads = [(i, _key(line[3:])) for i, line in _outside_fences(md) if line.startswith("## ")]
    start, end = heads[-1][0] if heads else 0, len(lines)
    for n, (_, key) in enumerate(heads):
        if topic and key == _key(topic):
            start = heads[n][0]
            end = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
            break
    end = next((i for i, line in _outside_fences(md)
                if start < i < end and line.startswith("### ") and _key(line[4:]) == "section summary"), end)
    before, after = "\n".join(lines[:end]).rstrip(), "\n".join(lines[end:]).lstrip()
    return before + "\n\n" + block.strip() + ("\n\n" + after if after else "")


def _clean(text: str, out_dir: Path) -> str:
    """Keeps an answer inside its topic: no big headings, no pictures that do not exist."""
    lines = text.strip().split("\n")
    for i, line in _outside_fences(text.strip()):
        lines[i] = re.sub(r"^#{1,6} +", "#### ", line)
    text = "\n".join(lines)
    text = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)",
                  lambda m: m.group(0) if (Path(out_dir) / m.group(2).strip()).is_file() else "", text)
    if len(re.findall(r"^\s*```", text, re.M)) % 2:
        text += "\n```"      # a cut-off code block must not swallow the rest of the notes
    return text.strip()


# ------------------------------------------------------------- finding the moment
def section_for(doubt: Doubt, sections: list[Section]) -> int:
    """The part being taught when the question was typed."""
    best = 0
    for i, sec in enumerate(sections):
        # A muted recording has no speech, so its slides give the time instead.
        start = sec.start if sec.start is not None else next((s.time for s in sec.slides if s.time is not None), None)
        if start is not None and start <= doubt.time:
            best = i
    return best


def slide_for(doubt: Doubt, sections: list[Section]):
    """The slide on screen when the question was typed."""
    shown = [s for sec in sections for s in sec.slides if s.image and s.time is not None and s.time <= doubt.time]
    return max(shown, key=lambda s: s.time) if shown else None


def _lecture_text(sections: list[Section], own: int) -> tuple[str, bool]:
    """What was said and shown, nearest parts first when it does not all fit. Returned in lecture order."""
    picked: dict[int, str] = {}
    left, cut = LECTURE_CHARS, False
    for i in sorted(range(len(sections)), key=lambda k: (abs(k - own), k)):
        sec = sections[i]
        lines = [f"[{fmt_time(s.start)}] {s.speaker}: {s.text}" for s in sec.segments]
        lines += [f"Slide {s.index}: " + s.text.replace("\n", " | ")[:800] for s in sec.slides if s.text]
        lines += [f"From {name}: {text}" for name, text in sec.documents]
        text = "\n".join(lines)
        if len(text) > left:
            text, cut = text[:max(0, left)], True
        left -= len(text)
        if text:
            picked[i] = f"PART {i + 1}\n{text}"
    return "\n\n".join(picked[i] for i in sorted(picked)), cut


# ------------------------------------------------------------- asking the AI
def answers_prompt(batch: list[Answer], sections: list[Section], bodies: list[str], title: str,
                   notes_language: str, custom: str, image_mode: str) -> str:
    own = batch[0].section
    lecture, cut = _lecture_text(sections, own)
    parts = [ROLE, "", PLAIN_ENGLISH, "",
             "While listening to a lecture, a student typed the questions below so they would not forget them. "
             "Answer every one, so the doubt is fully cleared.", ""]
    if title:
        parts.append(f"The lecture is called '{title}'.\n")
    parts.append("""For each question write exactly this, and nothing before, between or after:
=== ANSWER <question number> ===
TOPIC: <the one topic from the TOPICS list that the question belongs to, copied word for word>
COVERED: <yes, partly or no>
<the answer in Markdown>

How to answer:
- Start with the direct answer in one or two sentences. Then explain why, in small steps, with a short example.
- Tie it to the lecture: say which idea from the topic it connects to, and use what the teacher said about it,
  even if the teacher explained it later than the question was typed.
- The student typed quickly. If a question is short or unclear, use the time and what was being taught then to
  work out what was meant, and say how you read it.
- COVERED is about the lecture material below only. Use yes when the lecture itself answers the question,
  partly when it answers some of it, and no when it does not.
- For partly, start each paragraph that goes past the lecture with "**Beyond the lecture:**".
- If you are not sure about something, say so. Never make up what the teacher said.
- Maths goes in $...$ or $$...$$, code in fenced blocks. Do not use headings.""")
    if notes_language and notes_language.lower() != "english":
        parts.append(f"- Write the answers in {notes_language}. Keep the words ANSWER, TOPIC, COVERED, yes, partly "
                     "and no in English.")
    if custom.strip():
        parts.append("\nExtra instructions from the user:\n" + custom.strip())

    parts += ["", "TOPICS"]
    for i, body in enumerate(bodies):
        parts += [f"- {t}" for t in topics(body)]
    parts += ["", "STUDENT QUESTIONS"]
    for a in batch:
        line = f"QUESTION {a.number} (typed at {fmt_time(a.doubt.time)}, during part {a.section + 1}): {a.doubt.text}"
        slide = slide_for(a.doubt, sections)
        if slide and image_mode == "files":
            line += f"\n  On screen at that time: {slide.image} (open it with the Read tool if it helps)"
        elif slide and image_mode == "attached":
            line += f"\n  On screen at that time: slide {slide.index}, attached"
        parts.append(line)
    parts += ["", f"NOTES ALREADY WRITTEN FOR PART {own + 1} (do not repeat them, build on them)",
              bodies[own][:OWN_NOTES_CHARS], "",
              "LECTURE MATERIAL" + (" (some of it was left out because the lecture is long)" if cut else ""), lecture]
    return "\n".join(parts)


_SPLIT = re.compile(r"^[ \t*#]*={2,}[ \t]*ANSWER[ \t]+(\d+)[ \t]*={2,}[ \t*]*$", re.M | re.I)


def parse_answers(text: str) -> dict[int, tuple[str, str, str]]:
    """{question number: (topic, covered, answer)} from the AI's reply."""
    found: dict[int, tuple[str, str, str]] = {}
    pieces = _SPLIT.split(text)
    for num, body in zip(pieces[1::2], pieces[2::2]):
        topic = covered = ""
        lines = body.strip().split("\n")
        while lines:
            m = re.match(r"^[\s*]*(TOPIC|COVERED)[\s*]*:[\s*]*(.*?)[\s*]*$", lines[0], re.I)
            if m and m.group(1).upper() == "TOPIC":
                topic = m.group(2).lstrip("#- ").strip()
            elif m:
                word = re.match(r"[a-z]*", m.group(2).lower()).group(0)
                covered = {"yes": "yes", "partly": "partly", "partially": "partly", "no": "no"}.get(word, "")
            elif lines[0].strip():
                break
            lines.pop(0)
        answer = "\n".join(lines).strip()
        if answer:
            # When the AI did not say, take the careful reading and ask the reader to check.
            found[int(num)] = (topic, covered or "partly", answer)
    return found


class DoubtAnswerer:
    def __init__(self, writer: FallbackWriter, out_dir: Path, settings, progress):
        self.w, self.out, self.s, self.p = writer, Path(out_dir), settings, progress

    def answer(self, m: Material, sections: list[Section], bodies: list[str]) -> tuple[list[str], list[Answer]]:
        """Answers every question and returns the parts with the answers placed in them."""
        if not m.doubts or not sections:
            return bodies, []
        answers = [Answer(n, d, section_for(d, sections)) for n, d in enumerate(m.doubts, start=1)]
        for i in range(len(sections)):
            mine = [a for a in answers if a.section == i]
            for k in range(0, len(mine), BATCH):
                batch = mine[k:k + BATCH]
                self._ask(batch, sections, bodies, m.title_hint)
                missed = [a for a in batch if not a.text]
                if len(batch) > 1:
                    for a in missed:      # a question the AI skipped is asked again on its own
                        self._ask([a], sections, bodies, m.title_hint)
        self._place(answers, bodies)
        left = sum(1 for a in answers if not a.text)
        if left:
            self.p.warn(f"{left} of your {len(answers)} questions could not be answered by an AI. They are in the "
                        "notes with what was said at that time. Press Remake in My notes to try again.")
        out = list(bodies)
        for i in range(len(sections)):
            # Several questions can share a topic. They are added one after another, under one heading.
            groups: dict[str, list[Answer]] = {}
            for a in answers:
                if a.section == i:
                    groups.setdefault(_key(a.topic), []).append(a)
            for group in groups.values():
                block = "### Your questions answered\n\n" + "\n\n".join(self._block(a, sections) for a in group)
                out[i] = insert_under(out[i], group[0].topic, block)
        return out, answers

    def _ask(self, batch: list[Answer], sections: list[Section], bodies: list[str], title: str) -> None:
        images: list[Path] = []
        for a in batch:
            slide = slide_for(a.doubt, sections)
            if slide and (self.out / slide.image).exists() and self.out / slide.image not in images:
                images.append(self.out / slide.image)

        def build(mode: str) -> Request:
            prompt = answers_prompt(batch, sections, bodies, title, self.s.notes_language,
                                    self.s.custom_instructions, mode)
            return Request(prompt=prompt, images=images if mode == "attached" else [], workdir=self.out)

        reply = self.w.generate(build)
        if not reply:
            return
        found = parse_answers(reply)
        for a in batch:
            if a.number in found:
                a.topic, a.covered, text = found[a.number]
                a.text = _clean(text, self.out)

    @staticmethod
    def _place(answers: list[Answer], bodies: list[str]) -> None:
        """Turns the topic the AI named into a real place, else stays with the part of that time."""
        for a in answers:
            order = sorted(range(len(bodies)), key=lambda k: (abs(k - a.section), k))
            for i in order:
                match = next((t for t in topics(bodies[i]) if a.topic and _key(t) == _key(a.topic)), None)
                if match:
                    a.section, a.topic = i, match
                    break
            else:
                last = topics(bodies[a.section])
                a.topic = last[-1] if last else ""

    def _block(self, a: Answer, sections: list[Section]) -> str:
        head = (f'<a id="my-question-{a.number}"></a>\n\n'
                f"**You asked at {fmt_time(a.doubt.time)}:** {escape(a.doubt.text)}\n\n")
        if a.text:
            return head + f"> {LABELS[a.covered]}\n\n{a.text}"
        near = [s for sec in sections for s in sec.segments
                if s.end >= a.doubt.time - AROUND_SECONDS and s.start <= a.doubt.time + AROUND_SECONDS]
        said = " ".join(s.text for s in near)[:1500]
        return head + "> **Not answered yet.** No AI was available for this question." + (
            f"\n\n**What was said around that time:** {escape(said)}" if said else "")


def summary(answers: list[Answer]) -> list[str]:
    """The list near the top of the notes, with a link to each answer."""
    if not answers:
        return []
    lines = ["## Your questions", "", "You typed these during the lecture. Press a question number to jump to its answer.", ""]
    for a in answers:
        # Square brackets and maths cannot sit safely inside a link, so the link is on the number.
        where = f", under {a.topic}" if a.topic else ""
        lines.append(f"- [Question {a.number}](#my-question-{a.number}) at {fmt_time(a.doubt.time)}: "
                     f"{escape(a.doubt.text)} *({SHORT_LABELS[a.covered if a.text else '']}{where})*")
    return lines + [""]
