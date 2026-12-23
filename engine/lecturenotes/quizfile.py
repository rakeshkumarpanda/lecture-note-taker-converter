"""The quiz as a file for other programs: Moodle (GIFT), Canvas (QTI) and spreadsheets (CSV).

Moodle and Canvas show formulas written between \\( and \\), so maths is written that way there.
"""
from __future__ import annotations

import csv
import html
import io
import json
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from .cards import SAVED_AS
from .phone import markdown
from .study import CannotMake

FILES = {"gift": "quiz-moodle.txt", "csv": "quiz.csv", "qti": "quiz-canvas.zip"}
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def _latex(tex: str, options: dict) -> str:
    tex = html.escape(" ".join(tex.split()))
    return f"\\[{tex}\\]" if options.get("display_mode") else f"\\({tex}\\)"


def to_html(text: str) -> str:
    """HTML on one line, because an empty line ends a question in a GIFT file."""
    out = markdown(_latex).render(_CONTROL.sub("", text or "")).strip()
    out = re.sub(r"<pre>.*?</pre>", lambda m: m.group(0).rstrip().replace("\n</code>", "</code>").replace("\n", "<br>"), out, flags=re.S)
    out = " ".join(out.split("\n"))
    one = re.fullmatch(r"<p>((?:(?!</?p>).)*)</p>", out)
    return one.group(1) if one else out


def _plain(text: str) -> str:
    return " ".join(_CONTROL.sub("", text or "").split())


# ------------------------------------------------------------- Moodle
def _gift(text: str) -> str:
    return re.sub(r"([\\~=#{}:])", r"\\\1", text)


def gift(title: str, quiz: list[dict]) -> bytes:
    category = _plain(title).replace("/", "-")
    out = [f"$CATEGORY: $course$/top/{category}"]
    for n, item in enumerate(quiz, start=1):
        lines = [f"::{_gift(f'{n:03d} ' + _plain(item['topic'])[:80])}::[html]{_gift(to_html(item['q']))}{{"]
        lines += [("=" if i == item["answer"] else "~") + _gift(to_html(o)) for i, o in enumerate(item["options"])]
        if item.get("why"):
            lines.append("####" + _gift(to_html(item["why"])))
        out.append("\n".join([*lines, "}"]))
    return ("\n\n".join(out) + "\n").encode("utf-8")


# ------------------------------------------------------------- spreadsheets
def _cell(text: str) -> str:
    """A cell that starts like a sum would be worked out by the spreadsheet, so it is marked as text."""
    text = _plain(text)
    return "'" + text if text[:1] in "=+-@" and text and not re.fullmatch(r"[+-]?\d+([.,]\d+)?", text) else text


def as_csv(title: str, quiz: list[dict]) -> bytes:
    buf = io.StringIO()
    rows = csv.writer(buf, lineterminator="\r\n")
    rows.writerow(["Question", "A", "B", "C", "D", "Answer", "Why", "Topic"])
    for item in quiz:
        options = (item["options"] + [""] * 4)[:4]
        rows.writerow([_cell(item["q"]), *map(_cell, options), "ABCD"[item["answer"]], _cell(item.get("why", "")), _cell(item["topic"])])
    return buf.getvalue().encode("utf-8-sig")      # the mark at the start lets Excel read every script


# ------------------------------------------------------------- Canvas
def _add(parent: ET.Element, tag: str, text: str | None = None, **attrs: str) -> ET.Element:
    el = ET.SubElement(parent, tag, attrs)
    el.text = text
    return el


def _material(parent: ET.Element, text: str) -> None:
    _add(_add(parent, "material"), "mattext", to_html(text), texttype="text/html")


def qti(title: str, quiz: list[dict]) -> bytes:
    title = _plain(title)
    root = ET.Element("questestinterop", {"xmlns": "http://www.imsglobal.org/xsd/ims_qtiasiv1p2"})
    section = _add(_add(root, "assessment", ident="lecture_quiz", title=title), "section", ident="root_section")
    for n, item in enumerate(quiz, start=1):
        q = _add(section, "item", ident=f"q{n}", title=_plain(item["topic"])[:120] or f"Question {n}")
        fields = _add(_add(q, "itemmetadata"), "qtimetadata")
        for label, entry in (("question_type", "multiple_choice_question"), ("points_possible", "1")):
            f = _add(fields, "qtimetadatafield")
            _add(f, "fieldlabel", label)
            _add(f, "fieldentry", entry)
        shown = _add(q, "presentation")
        _material(shown, item["q"])
        choices = _add(_add(shown, "response_lid", ident="response1", rcardinality="Single"), "render_choice")
        for i, option in enumerate(item["options"]):
            _material(_add(choices, "response_label", ident=f"q{n}c{i}"), option)
        marking = _add(q, "resprocessing")
        _add(_add(marking, "outcomes"), "decvar", maxvalue="100", minvalue="0", varname="SCORE", vartype="Decimal")
        if item.get("why"):
            always = _add(marking, "respcondition", **{"continue": "Yes"})
            _add(_add(always, "conditionvar"), "other")
            _add(always, "displayfeedback", feedbacktype="Response", linkrefid="general_fb")
        right = _add(marking, "respcondition", **{"continue": "No"})
        _add(_add(right, "conditionvar"), "varequal", f"q{n}c{item['answer']}", respident="response1")
        _add(right, "setvar", "100", action="Set", varname="SCORE")
        if item.get("why"):
            _material(_add(_add(q, "itemfeedback", ident="general_fb"), "flow_mat"), item["why"])

    manifest = ET.Element("manifest", {"identifier": "lecture_notes_quiz", "xmlns": "http://www.imsglobal.org/xsd/imscp_v1p1"})
    about = _add(manifest, "metadata")
    _add(about, "schema", "IMS Content")
    _add(about, "schemaversion", "1.1.3")
    _add(manifest, "organizations")
    res = _add(_add(manifest, "resources"), "resource", identifier="quiz", type="imsqti_xmlv1p2", href="quiz.xml")
    _add(res, "file", href="quiz.xml")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, tree in (("imsmanifest.xml", manifest), ("quiz.xml", root)):
            z.writestr(name, ET.tostring(tree, encoding="utf-8", xml_declaration=True))
    return buf.getvalue()


def export(folder: str | Path, kind: str) -> str:
    folder = Path(folder)
    try:
        study = json.loads((folder / SAVED_AS).read_text(encoding="utf-8"))
        quiz = study.get("quiz") or []
    except (OSError, ValueError):
        quiz = []
    if not quiz:
        raise CannotMake("There is no quiz here. Press Remake in My notes with an AI connected, then try again.")
    make = {"gift": gift, "csv": as_csv, "qti": qti}[kind]
    (folder / FILES[kind]).write_bytes(make(study.get("title") or "Lecture quiz", quiz))
    return FILES[kind]
