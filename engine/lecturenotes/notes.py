"""Turn sections into one Markdown study document."""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from . import prompts
from .doubts import Answer, DoubtAnswerer, summary
from .llm import FallbackWriter, Request
from .model import Material, Section, fmt_time
from .progress import Progress

# ------------------------------------------------------------- plain English
PLAIN_SWAPS = [
    (r"\butilis(e|es|ed|ing)\b", {"e": "use", "es": "uses", "ed": "used", "ing": "using"}),
    (r"\butiliz(e|es|ed|ing)\b", {"e": "use", "es": "uses", "ed": "used", "ing": "using"}),
    (r"\bfacilitat(e|es|ed|ing)\b", {"e": "help", "es": "helps", "ed": "helped", "ing": "helping"}),
    (r"\bcommenc(e|es|ed|ing)\b", {"e": "start", "es": "starts", "ed": "started", "ing": "starting"}),
    (r"\belucidat(e|es|ed|ing)\b", {"e": "explain", "es": "explains", "ed": "explained", "ing": "explaining"}),
    (r"\bascertain(|s|ed|ing)\b", {"": "find out", "s": "finds out", "ed": "found out", "ing": "finding out"}),
    (r"\bdelv(e|es|ed|ing) into\b", {"e": "look at", "es": "looks at", "ed": "looked at", "ing": "looking at"}),
    (r"\bendeavou?r(|s)\b", {"": "try", "s": "tries"}),
]
PLAIN_PHRASES = {
    r"\bin order to\b": "to",
    r"\bprior to\b": "before",
    r"\bsubsequently\b": "later",
    r"\ba myriad of\b": "many",
    r"\bmyriad\b": "many",
    r"\ba plethora of\b": "lots of",
    r"\bnumerous\b": "many",
    r"\bin the event that\b": "if",
    r"\bdue to the fact that\b": "because",
    r"\bwith regard to\b": "about",
    r"\bit is important to note that\s*": "",
    r"\bit is worth noting that\s*": "",
}

_PROTECT = re.compile(r"(```.*?```|\$\$.*?\$\$|\$[^$\n]+\$|`[^`\n]+`|\]\([^)]*\))", re.S)


def _match_case(src: str, repl: str) -> str:
    if src[:1].isupper() and repl:
        return repl[0].upper() + repl[1:]
    return repl


def plain_english(md: str) -> str:
    """Swap showy words for plain ones, outside code, maths and links."""
    pieces = _PROTECT.split(md)
    out = []
    for i, piece in enumerate(pieces):
        if i % 2 == 1:
            out.append(piece)
            continue
        for pat, table in PLAIN_SWAPS:
            piece = re.sub(pat, lambda m, t=table: _match_case(m.group(0), t[m.group(1).lower()]), piece, flags=re.I)
        for pat, repl in PLAIN_PHRASES.items():
            piece = re.sub(pat, lambda m, r=repl: _match_case(m.group(0), r), piece, flags=re.I)
        out.append(piece)
    return "".join(out)


# ------------------------------------------------------------- cleaning
def clean_ai_markdown(text: str, out_dir: Path) -> str:
    t = text.strip()
    # Whole answer wrapped in a code fence
    m = re.match(r"^```(?:markdown|md)?\s*\n(.*)\n```\s*$", t, re.S)
    if m:
        t = m.group(1).strip()
    # Chatter before the first heading
    first = re.search(r"^#{1,3} ", t, re.M)
    if first and first.start() > 0 and first.start() < 400:
        t = t[first.start():]

    # Drop image links that point to files that do not exist
    def fix_img(mm: re.Match) -> str:
        path = mm.group(2).strip()
        if re.match(r"^https?://", path) or (out_dir / path).exists():
            return mm.group(0)
        return ""
    t = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", fix_img, t)
    # A top level "# " heading inside a section would break the outline
    t = re.sub(r"^# (?!#)", "## ", t, flags=re.M)
    return t.strip()


def _digest(md: str, limit: int) -> str:
    keep = []
    for line in md.splitlines():
        s = line.strip()
        if s.startswith("#") or (s.startswith(("- ", "* ")) and len(keep) % 3 == 0) or s.startswith("$$"):
            keep.append(s[:300])
    text = "\n".join(keep)
    return text[:limit]


# ------------------------------------------------------------- no-AI notes
def basic_section(sec: Section) -> str:
    lines = [f"## Part {sec.number}" + (f" ({fmt_time(sec.start)} to {fmt_time(sec.end)})" if sec.start is not None else "")]
    for sl in sec.slides:
        lines.append("")
        if sl.image:
            lines.append(f"![Slide {sl.index}]({sl.image})")
        if sl.text:
            lines.append("")
            lines.append("> " + sl.text.replace("\n", "  \n> "))
    if sec.qa:
        lines += ["", "### Questions from the lecture", ""]
        for q in sec.qa:
            lines.append(f"**{q.question.speaker} asked:** {q.question.text}  ")
            lines.append(f"**Answer given:** {q.answer_text}")
            lines.append("")
    if sec.segments:
        lines += ["", "### What was said", ""]
        para: list[str] = []
        speaker = None
        for s in sec.segments:
            if s.speaker != speaker and para:
                lines.append(f"**{speaker}:** " + " ".join(para))
                lines.append("")
                para = []
            speaker = s.speaker
            para.append(s.text)
        if para:
            lines.append(f"**{speaker}:** " + " ".join(para))
    for name, text in sec.documents:
        lines += ["", f"### From {name}", "", text[:6000]]
    return "\n".join(lines)


# ------------------------------------------------------------- main
class NotesWriter:
    def __init__(self, writer: FallbackWriter, out_dir: Path, settings, progress: Progress):
        self.w = writer
        self.out = Path(out_dir)
        self.s = settings
        self.p = progress

    def write_section(self, sec: Section, total: int, title: str, previous: list[str]) -> tuple[str, bool]:
        images = [self.out / s.image for s in sec.slides if s.image and (self.out / s.image).exists()]

        def build(mode: str) -> Request:
            prompt = prompts.section_prompt(sec, total, title, previous, self.s.depth, self.s.notes_language,
                                            self.s.custom_instructions, mode)
            return Request(prompt=prompt, images=images if mode == "attached" else [], workdir=self.out)

        text = self.w.generate(build)
        if not text:
            return basic_section(sec), False
        text = clean_ai_markdown(text, self.out)
        if self._review_on():
            self.p.info(f"Double-checking maths, proofs and answers in part {sec.number}")
            checked = self.w.generate(lambda mode: Request(prompts.review_prompt(text), [], self.out))
            if checked:
                checked = clean_ai_markdown(checked, self.out)
                # Guard against a cut-off answer: keep the first draft if much was lost.
                if len(checked) >= 0.7 * len(text) and checked.count("```") % 2 == 0:
                    text = checked
        return self.add_missing_recaps(text), True

    def add_missing_recaps(self, text: str) -> str:
        """Every topic ends with a short summary. Ask once more for any the AI left out."""
        from .study import RECAP, recap_of, split_at

        topics = split_at(text, 2)
        missing = [h for h, body in topics if h and not recap_of(body)]
        if not missing:
            return text
        answer = self.w.generate(lambda mode: Request(prompts.recap_prompt(text, missing), [], self.out))
        found = {h.lower(): body for h, body in split_at(clean_ai_markdown(answer or "", self.out), 2)
                 if h and body and not body.startswith("#")}
        out = []
        for h, body in topics:
            if h in missing and h.lower() in found:
                body = f"{body}\n\n### {RECAP}\n\n{found[h.lower()]}"
            out.append(f"## {h}\n\n{body}" if h else body)
        return "\n\n".join(out)

    def _review_on(self) -> bool:
        mode = getattr(self.s, "review", "auto")
        if mode == "on":
            return True
        if mode == "off":
            return False
        cur = self.w.current
        return cur is not None and cur.name in ("claude-code", "anthropic-api") and self.s.depth == "deep"

    def build(self, m: Material, sections: list[Section]) -> dict:
        total = len(sections)
        bodies: list[str] = []
        previous: list[str] = []
        ai_parts = 0
        for i, sec in enumerate(sections):
            self.p.step(f"Writing notes for part {i + 1} of {total}", 55 + 30 * i / max(1, total))
            body, used_ai = self.write_section(sec, total, m.title_hint, previous)
            ai_parts += int(used_ai)
            bodies.append(body)
            previous += [h.strip("# ").strip() for h in re.findall(r"^## .+$", body, re.M)]

        answers: list[Answer] = []
        if m.doubts:
            self.p.step(f"Answering your {len(m.doubts)} question{'' if len(m.doubts) == 1 else 's'}", 85)
            bodies, answers = DoubtAnswerer(self.w, self.out, self.s, self.p).answer(m, sections, bodies)

        title = m.title_hint or "Lecture notes"
        top, bottom = "", ""
        flashcards: list[tuple[str, str]] = []
        if ai_parts:
            self.p.step("Writing overview, glossary, formula sheet and quiz", 87)
            digest = _digest("\n\n".join(bodies), 24000)
            prompt = prompts.wrapup_prompt(m.title_hint, digest, self.s.depth, self.s.notes_language)
            wrap = self.w.generate(lambda mode: Request(prompt, [], self.out))
            if wrap:
                mt = re.search(r"^\s*\**TITLE:?\**\s*(.+)$", wrap, re.M)
                if mt and not m.title_hint:
                    title = mt.group(1).strip().strip("*#").strip()
                wrap = re.sub(r"^\s*\**TITLE:?\**.*$", "", wrap, count=1, flags=re.M)
                wrap = clean_ai_markdown(wrap, self.out)
                top_parts, bottom_parts = [], []
                for chunk in re.split(r"(?=^## )", wrap, flags=re.M):
                    if not chunk.strip():
                        continue
                    head = chunk.split("\n", 1)[0].lower()
                    (top_parts if ("overview" in head or "concept map" in head) else bottom_parts).append(chunk.strip())
                top, bottom = "\n\n".join(top_parts), "\n\n".join(bottom_parts)
            if self.s.include_flashcards:
                self.p.step("Making flashcards", 92)
                fc = self.w.generate(lambda mode: Request(prompts.flashcards_prompt(_digest("\n\n".join(bodies), 20000)),
                                                          [], self.out))
                for line in (fc or "").splitlines():
                    if "\t" in line:
                        q, a = line.split("\t", 1)
                        if q.strip() and a.strip():
                            flashcards.append((q.strip(), a.strip()))

        md = self.assemble(title, m, top, bodies, bottom, ai_parts, total, answers)
        if self.s.plain_english_pass:
            md = plain_english(md)
        return {"title": title, "markdown": md, "flashcards": flashcards, "ai_parts": ai_parts,
                "ai_used": list(self.w.used), "doubts": len(answers),
                "doubts_answered": sum(1 for a in answers if a.text)}

    def assemble(self, title: str, m: Material, top: str, bodies: list[str], bottom: str,
                 ai_parts: int, total: int, answers: list[Answer] | None = None) -> str:
        meta = [f"Made on {date.today():%d %B %Y}"]
        if m.duration:
            meta.append(f"recording length {fmt_time(m.duration)}")
        if m.slides:
            meta.append(f"{len(m.slides)} slides")
        if self.w.used:
            meta.append("written by " + " and ".join(self.w.used))
        out = [f"# {title}", "", "*" + ", ".join(meta) + "*", ""]
        if ai_parts < total:
            out += ["> **Note:** " + (
                "No AI was available, so these notes hold the organised transcript, slides and questions. "
                "For full study notes, open Settings in the app, sign in to Claude, ChatGPT or Gemini (or set up "
                "free local AI), then press Remake in My notes."
                if ai_parts == 0 else
                f"The AI wrote {ai_parts} of {total} parts. The other parts hold the organised transcript. "
                "Press Remake in My notes to try those parts again."), ""]
        for w in m.warnings:
            out += [f"> {w}", ""]
        if top:
            out += [top, ""]
        if m.bookmarks:
            out += ["## Moments you marked", ""]
            out += [f"- {fmt_time(b.time)}: {b.label}" for b in m.bookmarks]
            out.append("")
        out += summary(answers or [])
        for b in bodies:
            out += [b, ""]
        if bottom:
            out += [bottom, ""]
        if self.s.include_transcript and m.segments:
            out += ["## Appendix: full transcript", "", "<details><summary>Show transcript</summary>", ""]
            for s in m.segments:
                out.append(f"**[{fmt_time(s.start)}] {s.speaker}:** {s.text}  ")
            out += ["", "</details>", ""]
        return "\n".join(out).strip() + "\n"
