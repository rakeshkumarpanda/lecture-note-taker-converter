"""Teaching slides from finished notes.

The notes already hold everything from the lecture (speech, slides, board pictures, questions),
whatever it came from: a live class, a playing video, a link or files. So the slides are planned
from notes.md. The AI writes each slide in a simple line format that survives formulas, code and
answers that stop halfway. pptx_deck.py then draws the PowerPoint file.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from . import llm, prompts
from .config import Settings
from .model import fmt_time
from .notes import plain_english
from .progress import Progress

DECK_NAME = "slides.pptx"
TYPES = ("section", "concept", "diagram", "formula", "steps", "code", "compare", "question")
KEYS = ("title", "topic", "text", "point", "image", "remember", "say", "example", "mistake", "ask", "node", "edge", "math",
        "symbol", "problem", "step", "final", "code", "explain", "columns", "row", "question", "answer")
_MANY = {"point", "node", "edge", "symbol", "step", "explain", "row"}
_KEY = re.compile(r"^\s*(?:[-*]\s+)?\**(" + "|".join(KEYS) + r")\**\s*:\**\s?(.*)$", re.I)
_HEAD = re.compile(r"^\s*={3,}\s*\**([a-z]+)\**\s*=*\s*$", re.I)


# ---------------------------------------------------------------- reading the AI's answer
def parse_slides(text: str) -> list[dict]:
    """Reads the line format described in prompts.SLIDE_FORMAT. Unknown lines join the line above."""
    raw: list[dict] = []
    cur: dict | None = None
    key = None
    fence: list[str] | None = None
    mark = ""
    for line in (text or "").splitlines():
        if fence is not None:
            if line.strip().startswith(mark) and not line.strip().strip(mark[0]):
                cur["code"] = "\n".join(fence)
                fence = None
            else:
                fence.append(line)
            continue
        m = _HEAD.match(line)
        if m:
            cur, key = {"type": m.group(1).lower()}, None
            raw.append(cur)
            continue
        if cur is None:
            continue
        opening = re.match(r"^\s*(?:code\s*:)?\s*(`{3,}|~{3,})[\w+#.-]*\s*$", line, re.I)
        if opening and cur["type"] == "code" and "code" not in cur:
            fence, mark = [], opening.group(1)
            continue
        m = _KEY.match(line)
        if m:
            key, val = m.group(1).lower(), m.group(2).strip()
            if key in _MANY:
                cur.setdefault(key, []).append(val)
            elif cur.get(key):
                cur[key] += "\n" + val
            else:
                cur[key] = val
        elif key and line.strip() and not line.strip().startswith("```"):
            if key in _MANY:
                cur[key][-1] = (cur[key][-1] + " " + line.strip()).strip()
            else:
                cur[key] = ((cur.get(key) or "") + "\n" + line.strip()).strip()
    if fence and cur is not None:
        cur["code"] = "\n".join(fence)
    return raw


def _parts(value: str, n: int) -> list[str]:
    out = [p.strip() for p in re.split(r"\s*::\s+|\s+::\s*", value, maxsplit=n - 1)]
    return out + [""] * (n - len(out))


def _one_line(text: str) -> str:
    return re.sub(r"\s*\n\s*", " ", text or "").strip()


def _image(path: str, base: Path) -> str:
    """Only pictures that were saved with these notes."""
    m = re.search(r"assets/[\w.\-]+", path or "")
    return m.group(0) if m and ".." not in m.group(0) and (base / m.group(0)).is_file() else ""


def _lines_range(text: str) -> tuple[int, int]:
    nums = [int(x) for x in re.findall(r"\d+", text)[:2]]
    if not nums:
        return 0, 0
    return min(nums), max(nums)


def clean_slide(raw: dict, base: Path, topic: str = "") -> dict | None:
    """Checks one slide and fills what the drawing code needs. None when nothing useful is left."""
    kind = raw.get("type", "")
    s = {k: raw[k] for k in ("say", "example", "mistake") if raw.get(k)}
    s.update(type=kind, title=_one_line(raw.get("title", "")).strip("*# ").rstrip("."), topic=_one_line(raw.get("topic", "")) or topic,
             remember=_one_line(raw.get("remember", "")), text=_one_line(raw.get("text", "")), ask=_one_line(raw.get("ask", "")))
    img = _image(raw.get("image", ""), base)
    points = []
    for v in raw.get("point", []):
        head, text = _parts(v, 2) if "::" in v else ("", v)
        if head or text:
            points.append({"head": head.strip("* "), "text": text})

    if kind == "section":
        return s if s["title"] else None
    if kind == "diagram":
        nodes, names = [], {}
        for v in raw.get("node", []):
            a, b, c = _parts(v, 3)
            label = b or a
            if label and a not in names:
                names[a] = a
                names.setdefault(label, a)
                nodes.append({"id": a, "label": label, "note": c})
        edges = []
        for v in raw.get("edge", []):
            path, label = _parts(v, 2)
            ends = [e.strip() for e in re.split(r"\s*(?:-+>|→|=+>)\s*", path) if e.strip()]
            for a, b in zip(ends, ends[1:]):
                if a in names and b in names:
                    edges.append({"a": names[a], "b": names[b], "label": label})
        if len(nodes) >= 2 and not edges:
            edges = [{"a": a["id"], "b": b["id"], "label": ""} for a, b in zip(nodes, nodes[1:])]
        if len(nodes) >= 2 and len(nodes) <= 15:
            return {**s, "nodes": nodes, "edges": edges, "title": s["title"] or "How it fits together"}
        points = points or [{"head": n["label"], "text": n["note"]} for n in nodes]
        kind = "concept"
    if kind == "formula":
        symbols = []
        for v in raw.get("symbol", []):
            a, b = _parts(v, 2)
            if a and b:
                symbols.append({"symbol": a, "text": b})
        if raw.get("math"):
            return {**s, "math": _one_line(raw["math"]), "symbols": symbols, "title": s["title"] or "The formula"}
        points = points or [{"head": q["symbol"], "text": q["text"]} for q in symbols]
        kind = "concept"
    if kind == "steps":
        steps = []
        for v in raw.get("step", []):
            a, b = _parts(v, 2)
            if a or b:
                steps.append({"text": a, "math": b})
        if steps:
            return {**s, "problem": _one_line(raw.get("problem", "")), "steps": steps, "final": _one_line(raw.get("final", "")),
                    "title": s["title"] or "Step by step"}
        kind = "concept"
    if kind == "code":
        code = (raw.get("code") or "").strip("\n").rstrip()
        if code:
            explain = []
            for v in raw.get("explain", []):
                a, b = _parts(v, 2)
                if b:
                    lo, hi = _lines_range(a)
                    explain.append({"from": lo, "to": hi, "text": b})
            return {**s, "code": code, "explain": explain, "title": s["title"] or "The code"}
        kind = "concept"
    if kind == "compare":
        cols = [c.strip() for c in re.split(r"\s+::\s+", raw.get("columns", "")) if c.strip()]
        rows = []
        for v in raw.get("row", []):
            cells = [c.strip() for c in re.split(r"\s+::\s*", v)]
            if any(cells):
                rows.append((cells + [""] * len(cols))[:len(cols)])
        if 2 <= len(cols) <= 5 and rows:
            return {**s, "columns": cols, "rows": rows, "title": s["title"] or "Side by side"}
        kind = "concept"
    if kind == "question":
        q, a = _one_line(raw.get("question", "")), (raw.get("answer") or "").strip()
        if q and a:
            return {**s, "question": q, "answer": a, "title": s["title"] or "Think about it"}
        return None
    # A concept, or anything else that still has points or a picture.
    if not points and not img and s["text"]:
        points = [{"head": "", "text": s["text"]}]
    if (points or img) and s["title"]:
        return {**s, "type": "concept", "points": points, "image": img}
    return None


def read_answer(text: str, base: Path, plain: bool = True) -> list[dict]:
    slides, topic = [], ""
    for raw in parse_slides(plain_english(text) if plain else text):
        s = clean_slide(raw, base, topic)
        if s:
            if s["type"] == "section":
                topic = s["title"]
            slides.append(s)
    return slides


# ---------------------------------------------------------------- the notes, cut into parts
def split_heads(md: str, level: int = 2) -> list[tuple[str, str]]:
    """(heading, text below it) for each heading of this level, leaving code blocks alone."""
    out: list[tuple[str, list[str]]] = [("", [])]
    fence = ""
    for line in md.splitlines():
        m = re.match(r"^\s*(`{3,}|~{3,})", line)
        if m:
            if not fence:
                fence = m.group(1)
            elif line.strip().startswith(fence):
                fence = ""
        if not fence and line.startswith("#" * level + " "):
            out.append((line[level:].strip(), []))
        else:
            out[-1][1].append(line)
    return [(h, "\n".join(b).strip()) for h, b in out if h or "\n".join(b).strip()]


_AROUND = ("overview", "concept map", "formula sheet", "glossary", "self-test quiz", "where to go next")
_SKIP = ("appendix", "moments you marked")


def cut_notes(md: str, limit: int) -> tuple[list[str], str, dict[str, str]]:
    """Returns (parts for the AI, date line, the overview, glossary and other parts around the topics)."""
    around: dict[str, str] = {}
    topics: list[str] = []
    md = re.sub(r'<a id="[^"]*"></a>\s*', "", md)
    for head, body in split_heads(md):
        low = head.lower()
        # "Your questions" is only a list of links. The answers sit under the topics.
        if not head or low.startswith(_SKIP) or low == "your questions":
            continue
        name = next((a for a in _AROUND if low.startswith(a)), "")
        if name and name not in around:
            around[name] = body
            continue
        whole = f"## {head}\n\n{body}"
        if len(whole) <= 2 * limit:
            topics.append(whole)
            continue
        # A very long topic is cut at its sub-headings, each piece keeping the topic's name.
        piece = ""
        for sub, text in split_heads(body, 3):
            add = (f"### {sub}\n\n" if sub else "") + text + "\n\n"
            for k in range(0, len(add), 2 * limit):
                bit = add[k:k + 2 * limit]
                if piece and len(piece) + len(bit) > limit:
                    topics.append(f"## {head}\n\n{piece}")
                    piece = ""
                piece += bit
        if piece.strip():
            topics.append(f"## {head}\n\n{piece}")
    parts: list[str] = []
    for t in topics:
        if parts and len(parts[-1]) + len(t) <= limit:
            parts[-1] += "\n\n" + t
        else:
            parts.append(t)
    made = re.search(r"^\*Made on ([^,*]+)", md, re.M)
    return parts, made.group(1) if made else "", around


# ---------------------------------------------------------------- slides without AI
def _own_questions(text: str) -> list[dict]:
    """The questions the user typed while recording. One that has no answer yet gets no slide."""
    out = []
    for piece in re.split(r"^\*\*You asked at [\d:]+:\*\*", text, flags=re.M)[1:]:
        question, _, answer = piece.strip().partition("\n")
        m = re.match(r"\s*> (\*\*.+?)\n\s*\n(.+)", answer, re.S)
        if not m or m.group(1).startswith("**Not answered yet"):
            continue
        source, full = m.group(1).replace("**", ""), m.group(2).strip()
        question = re.sub(r"\\([\\`*_\[\]<>#|~&])", r"\1", question)
        first = full.split("\n\n")[0]
        out.append({"type": "question", "title": "A question to clear up", "question": question,
                    "answer": first[:900], "say": f"{source}\n\n{full}"})
    return out


def basic_slides(part: str, base: Path) -> list[dict]:
    """Plain slides taken straight from the notes, for when no AI can plan them."""
    raw: list[dict] = []
    for head, body in split_heads(part):
        raw.append({"type": "section", "title": head})
        subs = split_heads(body, 3) or [("", body)]
        images = re.findall(r"!\[[^\]]*\]\((assets/[^)]+)\)", body)
        said = next((t for h, t in subs if h.lower().startswith("what was said")), "")
        for sub, text in subs:
            low = sub.lower()
            if low.startswith("what was said"):
                continue
            if low.startswith("your questions answered"):
                raw += _own_questions(text)
                continue
            title = sub or head
            asked = re.findall(r"\*\*(?:[^*]*asked|Question):\*\*\s*(.+?)\s*\n+\*\*(?:Teacher said|Answer given|My answer):\*\*\s*(.+?)"
                               r"(?:\s*\n+\*\*(?:Fuller answer|Full answer):\*\*\s*(.+?))?(?=\n\s*\n|\Z)", text, re.S)
            for q, a, fuller in asked:
                raw.append({"type": "question", "title": "Asked in class", "question": q, "answer": (fuller or a)[:900]})
            if asked:
                continue
            for tex in re.findall(r"\$\$(.+?)\$\$", text, re.S)[:4]:
                raw.append({"type": "formula", "title": title, "math": tex.strip()})
            for lang, code in re.findall(r"^```([\w+#-]*)\n(.*?)^```", text, re.S | re.M)[:3]:
                if lang != "mermaid":
                    raw.append({"type": "code", "title": title, "code": code})
            clean = re.sub(r"^```.*?^```|\$\$.*?\$\$|<details>.*?</details>", "", text, flags=re.S | re.M)
            bullets = [re.sub(r"\s+", " ", b).strip() for b in re.findall(r"^[-*] (.+?)(?=\n[-*] |\n\s*\n|\Z)", clean, re.S | re.M)]
            points = []
            for b in bullets:
                m = re.match(r"\*\*(.{2,60}?)[:.]?\*\*[:.]?\s+(.+)", b)
                points.append(f"{m.group(1)} :: {m.group(2)}" if m else b.replace("::", ":"))
            for k in range(0, len(points), 5):
                raw.append({"type": "concept", "title": title, "point": points[k:k + 5],
                            "image": images.pop(0) if images else ""})
        for n, img in enumerate(images):
            raw.append({"type": "concept", "title": head, "image": img, "say": said[:3000] if n == 0 else ""})
        if said and not images:
            raw.append({"type": "concept", "title": head, "say": said[:6000],
                        "point": [x.strip() for x in re.split(r"(?<=[.?!])\s+", re.sub(r"\*\*[^*]+:\*\*", "", said))
                                  if 5 <= len(x.split()) <= 40][:5]})
    out, topic = [], ""
    for r in raw:
        s = clean_slide(r, base, topic)
        if s:
            topic = s["title"] if s["type"] == "section" else topic
            out.append(s)
    return out


def glossary_rows(table: str) -> list[tuple[str, str]]:
    rows = []
    for line in table.splitlines():
        # A bar inside maths or after a backslash does not end a cell.
        safe = re.sub(r"\$[^$]*\$|\\\|", lambda m: m.group(0).replace("|", "\x00"), line.strip())
        cells = [c.strip().replace("\\\x00", "|").replace("\x00", "|") for c in safe.strip("|").split("|")]
        if len(cells) >= 2 and cells[0] and not set(cells[0]) <= set(":- "):
            rows.append((cells[0].strip("*"), cells[1]))
    return rows[1:]          # without the heading row


def _join_sections(slides: list[dict]) -> list[dict]:
    """A topic cut into two parts must not get its divider twice."""
    out, last = [], None
    for s in slides:
        if s["type"] == "section":
            if s["title"].lower() == last:
                continue
            last = s["title"].lower()
        out.append(s)
    return out


# ---------------------------------------------------------------- main
def make_deck(folder: str | Path, settings: Settings, progress: Progress,
              backend_override: llm.Backend | None = None) -> dict:
    from .pptx_deck import DeckBuilder

    base = Path(folder)
    notes = base / "notes.md"
    if not notes.exists():
        raise SystemExit("No notes were found in that folder, so slides cannot be made.")
    out = base / DECK_NAME
    _check_free(out)
    md = notes.read_text(encoding="utf-8")
    meta_file = base / "meta.json"
    meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.exists() else {}
    title = meta.get("title") or "Lecture"
    parts, made, around = cut_notes(md, settings.max_section_chars)

    progress.step("Choosing the AI that plans the slides", 2)
    chain = [backend_override] if backend_override is not None else llm.resolve_chain(settings)
    if not chain:
        progress.warn("No AI is available, so the slides hold the main points of the notes as they are.")
    writer = llm.FallbackWriter(chain, progress.warn)

    def ask(prompt: str, images: list[Path]) -> list[dict]:
        for attempt in range(2):
            again = "" if attempt == 0 else "\n\nYour last answer could not be read. Follow the slide format exactly."
            text = writer.generate(lambda mode: llm.Request(prompt + again, images if mode == "attached" else [], base))
            if not text:
                return []
            slides = read_answer(text, base, settings.plain_english_pass)
            if slides:
                return slides
        return []

    body: list[dict] = []
    basic = 0
    for i, part in enumerate(parts):
        progress.step(f"Planning slides for part {i + 1} of {len(parts)}", 5 + 75 * i / max(1, len(parts)))
        images = [base / p for p in dict.fromkeys(re.findall(r"\]\((assets/[^)]+)\)", part)) if (base / p).is_file()]
        got = ask(prompts.slides_prompt(part, i + 1, len(parts), title, settings.depth, settings.notes_language,
                                        settings.custom_instructions), images)
        if not got:
            basic += 1
            got = basic_slides(part, base)
        elif got[0]["type"] != "section" and not body:
            head = re.match(r"## (.+)", part)
            got.insert(0, {"type": "section", "title": head.group(1) if head else title, "text": ""})
        body += got
    if basic and writer.used:
        progress.warn(f"The AI could not plan {basic} of {len(parts)} parts. Those slides hold the main points of the notes.")
    body = _join_sections(body)

    opening, closing = [], []
    if writer.used and body:
        progress.step("Planning the opening and the recap", 82)
        heads = "\n".join(f"- {s['title']}" + (f": {s['text']}" if s.get("text") else "") for s in body if s["type"] == "section")
        ends = ask(prompts.slides_ends_prompt(title, heads, around, settings.notes_language), [])
        cut = next((k for k, s in enumerate(ends) if s["type"] == "section"), len(ends))
        opening = [s for s in ends[:cut] if s["type"] != "section"]
        closing = ends[cut:]
    if not body:
        raise SystemExit("The notes hold no topics, so slides cannot be made.")

    names = [s["title"] for s in body if s["type"] == "section"]
    sub = [x for x in (f"Lecture of {fmt_time(meta['duration'])}" if meta.get("duration") else "", made) if x]
    slides = [{"type": "cover", "title": title, "text": "\n".join(sub)}]
    if len(names) > 1:
        slides.append({"type": "agenda", "title": "What we will cover", "items": names})
    slides += opening + body + closing
    words = glossary_rows(around.get("glossary", ""))[:40]
    if words:
        slides.append({"type": "words", "title": "Words to know", "rows": words})

    progress.step("Drawing the slides", 92)
    (base / "slides.json").write_text(json.dumps(slides, indent=1, ensure_ascii=False), encoding="utf-8")
    temp = base / ".slides_new.pptx"
    try:
        count = DeckBuilder(base).build(slides, title, temp)
        if out.exists():         # it may hold the user's own changes
            os.replace(out, base / "slides_previous.pptx")
        os.replace(temp, out)
    finally:
        temp.unlink(missing_ok=True)

    if meta:
        meta.update(deck=DECK_NAME, deck_slides=count, deck_ai=list(writer.used))
        meta_file.write_text(json.dumps(meta, indent=1), encoding="utf-8")
    result = {"title": title, "deck": DECK_NAME, "deck_slides": count, "deck_ai": list(writer.used), "deck_basic_parts": basic}
    progress.done("Slides are ready", **result, out_dir=str(base))
    return result


def _check_free(out: Path) -> None:
    """On Windows a file that is open in PowerPoint cannot be replaced. Say so before any AI is used."""
    for f in (out, out.with_name("slides_previous.pptx")):
        if f.exists():
            try:
                with open(f, "r+b"):
                    pass
            except OSError as exc:
                raise SystemExit(f"{f.name} is open in another program. Close it, then press Make slides again.") from exc
