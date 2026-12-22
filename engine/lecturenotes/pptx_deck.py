"""Draws the teaching slides as a PowerPoint file with real, editable shapes and animations.

Everything appears one click at a time, in the order a teacher explains it. With the
animations finished (or printed), each slide shows the complete picture.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml import parse_xml
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

from .mathpic import MathPic, Run, math_picture, plain, rich, strip_dollars

W, H = 13.333, 7.5
LEFT, RIGHT = 0.65, 12.68
WIDE = RIGHT - LEFT
TOP, BOTTOM = 1.65, 6.2            # room for the main content
STRIP_Y, STRIP_H = 6.35, 0.62      # the "Remember" line

INK, TEAL, AMBER, PALE, SAND, GREY, WHITE = (TC.TEXT_2, TC.ACCENT_1, TC.ACCENT_2, TC.BACKGROUND_2, TC.ACCENT_3,
                                             TC.ACCENT_4, TC.BACKGROUND_1)
THEME = {"dk1": "1F2933", "lt1": "FFFFFF", "dk2": "16323A", "lt2": "E8F2F3", "accent1": "1B7A83", "accent2": "C9551F",
         "accent3": "FFE7B3", "accent4": "5B6B73", "accent5": "4C8C4A", "accent6": "7A4E9C",
         "hlink": "1B7A83", "folHlink": "5B6B73"}
MATH_INK = THEME["dk2"]
MONO = "Courier New"


# ---------------------------------------------------------------- measuring text
_NARROW = set("iljtfrI.,:;'|!()[]{} /\\-°′")
_WIDE = set("mwMW@%…→⇒⇔")


def _char_w(ch: str) -> float:
    if ch in _NARROW:
        return 0.31
    if ch in _WIDE:
        return 0.87
    o = ord(ch)
    if 0x0300 <= o <= 0x036F or 0x20D0 <= o <= 0x20FF:
        return 0.0
    if 0x1100 <= o <= 0x11FF or 0x2E80 <= o <= 0xD7AF or 0xF900 <= o <= 0xFAFF or 0xFF00 <= o <= 0xFF60:
        return 1.0
    if ch.isupper():
        return 0.69
    return 0.56


def _run_w(text: str, pt: float, bold: bool, code: bool, level: int) -> float:
    if code:
        return len(text) * 0.6 * pt * 0.95 / 72
    w = sum(_char_w(c) for c in text) * pt / 72
    return w * (1.07 if bold else 1.0) * (0.67 if level else 1.0)


def text_lines(text: str, width: float, pt: float, bold: bool = False) -> int:
    """How many lines a text needs. Guesses a little high, so nothing runs over."""
    total = 0
    for para in (text or "").split("\n"):
        lines, x = 1, 0.0
        for r in rich(para):
            for word in re.findall(r"\s+|\S+", r.text):
                w = _run_w(word, pt, bold or r.bold, r.code, r.level)
                if x + w > width * 0.98 and x > 0:
                    if word.isspace():
                        continue
                    lines, x = lines + 1, 0.0
                while w > width:       # one very long word
                    lines, w = lines + 1, w - width
                x += w
        total += lines
    return total


def text_h(text: str, width: float, pt: float, bold: bool = False) -> float:
    return text_lines(text, width, pt, bold) * pt * 1.2 / 72 if text else 0.0


# ---------------------------------------------------------------- animations
@dataclass
class Effect:
    shape_id: int
    kind: str = "fade"          # fade, left (wipe from the left), top, right, bottom
    delay: int = 0
    is_text: bool = True        # false for pictures and lines
    filled: bool = False
    leaves: bool = False        # fades out again, such as the mark on the lines explained before


@dataclass
class Clicks:
    """What appears at each click."""
    steps: list[list[Effect]] = field(default_factory=list)

    def add(self, *shapes, kind: str = "fade", delay: int = 0, new: bool = True, leaves: bool = False) -> None:
        effects = []
        for sh in shapes:
            if sh is None:
                continue
            is_sp = sh._element.tag == qn("p:sp")
            has_text = is_sp and sh._element.find(qn("p:txBody")) is not None
            filled = has_text and sh._element.spPr.find(qn("a:noFill")) is None
            effects.append(Effect(sh.shape_id, kind, delay, has_text, filled, leaves))
        if not effects:
            return
        if new or not self.steps:
            self.steps.append(effects)
        else:
            self.steps[-1] += effects


_WIPES = {"left": (8, "wipe(left)"), "top": (1, "wipe(up)"), "right": (2, "wipe(right)"), "bottom": (4, "wipe(down)")}


def timing_xml(clicks: Clicks) -> str:
    n = [2]

    def nid() -> int:
        n[0] += 1
        return n[0]

    pars = []
    for step in clicks.steps:
        outer, inner = nid(), nid()
        effects = []
        for i, e in enumerate(step):
            preset, subtype, filt = (10, 0, "fade") if e.kind == "fade" else (22, *_WIPES[e.kind])
            grp = f' grpId="{int(e.leaves)}"' if e.is_text else ""
            tgt = f'<p:tgtEl><p:spTgt spid="{e.shape_id}"/></p:tgtEl>'
            show = (f'<p:set><p:cBhvr><p:cTn id="{nid()}" dur="1" fill="hold"><p:stCondLst>'
                    f'<p:cond delay="{499 if e.leaves else 0}"/></p:stCondLst></p:cTn>{tgt}<p:attrNameLst>'
                    f'<p:attrName>style.visibility</p:attrName></p:attrNameLst></p:cBhvr>'
                    f'<p:to><p:strVal val="{"hidden" if e.leaves else "visible"}"/></p:to></p:set>')
            move = (f'<p:animEffect transition="{"out" if e.leaves else "in"}" filter="{filt}"><p:cBhvr>'
                    f'<p:cTn id="{nid()}" dur="500"/>{tgt}</p:cBhvr></p:animEffect>')
            effects.append(
                f'<p:par><p:cTn id="{nid()}" presetID="{preset}" presetClass="{"exit" if e.leaves else "entr"}" '
                f'presetSubtype="{subtype}" fill="hold"{grp} nodeType="{"clickEffect" if i == 0 else "withEffect"}">'
                f'<p:stCondLst><p:cond delay="{e.delay}"/></p:stCondLst><p:childTnLst>'
                f'{move + show if e.leaves else show + move}</p:childTnLst></p:cTn></p:par>')
        pars.append(
            f'<p:par><p:cTn id="{outer}" fill="hold"><p:stCondLst><p:cond delay="indefinite"/></p:stCondLst><p:childTnLst>'
            f'<p:par><p:cTn id="{inner}" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst>'
            + "".join(effects) + "</p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par>")
    seen, builds = set(), []
    for e in (e for s in clicks.steps for e in s):
        if e.is_text and (e.shape_id, e.leaves) not in seen:
            seen.add((e.shape_id, e.leaves))
            builds.append(f'<p:bldP spid="{e.shape_id}" grpId="{int(e.leaves)}"{" animBg=" + chr(34) + "1" + chr(34) if e.filled else ""}/>')
    bld = f"<p:bldLst>{''.join(builds)}</p:bldLst>" if builds else ""
    slide_tgt = "<p:tgtEl><p:sldTgt/></p:tgtEl>"
    return ('<p:timing xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"><p:tnLst><p:par>'
            '<p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot"><p:childTnLst>'
            '<p:seq concurrent="1" nextAc="seek"><p:cTn id="2" dur="indefinite" nodeType="mainSeq"><p:childTnLst>'
            + "".join(pars) +
            f'</p:childTnLst></p:cTn><p:prevCondLst><p:cond evt="onPrev" delay="0">{slide_tgt}</p:cond></p:prevCondLst>'
            f'<p:nextCondLst><p:cond evt="onNext" delay="0">{slide_tgt}</p:cond></p:nextCondLst></p:seq>'
            f'</p:childTnLst></p:cTn></p:par></p:tnLst>{bld}</p:timing>')


# ---------------------------------------------------------------- template
def _new_presentation():
    """The blank deck: wide slides, one set of theme colours and fonts, four layouts."""
    prs = Presentation()
    grow = W / 10.0
    prs.slide_width, prs.slide_height = Inches(W), Inches(H)
    master = prs.slide_master
    for owner in (master, *prs.slide_layouts):
        for sh in owner.placeholders:
            if sh._element.spPr.find(qn("a:xfrm")) is not None:
                sh.left, sh.width = int(sh.left * grow), int(sh.width * grow)

    # Theme colours and fonts, so the whole deck can be restyled from the Design tab.
    part = next(r.target_part for r in master.part.rels.values() if r.reltype.endswith("/theme"))
    theme = etree.fromstring(part.blob)
    ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
    scheme = theme.find(".//a:clrScheme", ns)
    scheme.set("name", "Lecture")
    for el in scheme:
        name = etree.QName(el).localname
        for child in list(el):
            el.remove(child)
        etree.SubElement(el, qn("a:srgbClr")).set("val", THEME[name])
    for latin in theme.findall(".//a:fontScheme/*/a:latin", ns):
        latin.set("typeface", "Arial")
    part._blob = etree.tostring(theme, xml_declaration=True, encoding="UTF-8", standalone=True)

    layouts = {l.name: l for l in prs.slide_layouts}
    keep = {"cover": layouts["Title Slide"], "section": layouts["Section Header"], "content": layouts["Title Only"],
            "blank": layouts["Blank"]}
    for l in list(prs.slide_layouts):
        if l not in keep.values():
            prs.slide_layouts.remove(l)

    def place(sh, x, y, w, h, pt, color, anchor, bold=True):
        sh.left, sh.top, sh.width, sh.height = Inches(x), Inches(y), Inches(w), Inches(h)
        body = sh._element.txBody.find(qn("a:bodyPr"))
        for child in list(body):
            body.remove(child)
        for k in ("lIns", "rIns", "tIns", "bIns"):
            body.set(k, "0")
        body.set("anchor", anchor)
        lst = sh._element.txBody.find(qn("a:lstStyle"))
        for child in list(lst):
            lst.remove(child)
        lst.append(parse_xml(
            f'<a:lvl1pPr xmlns:a="{ns["a"]}" marL="0" indent="0" algn="l"><a:buNone/>'
            f'<a:defRPr sz="{int(pt * 100)}" b="{int(bold)}" cap="none"><a:solidFill><a:schemeClr val="{color}"/></a:solidFill>'
            '</a:defRPr></a:lvl1pPr>'))

    title = {}
    for key in ("cover", "section", "content"):
        for sh in keep[key].placeholders:
            title[(key, sh.placeholder_format.idx)] = sh
    place(title[("content", 0)], LEFT, 0.72, WIDE, 0.72, 30, "tx2", "t")
    place(title[("cover", 0)], 1.0, 2.0, 10.8, 1.9, 46, "bg1", "b")
    place(title[("cover", 1)], 1.0, 4.2, 10.8, 1.2, 20, "bg2", "t", False)
    place(title[("section", 0)], 3.3, 2.55, 9.2, 1.5, 40, "bg1", "b")
    place(title[("section", 1)], 3.3, 4.3, 9.2, 1.6, 20, "bg2", "t", False)
    for key in ("cover", "section"):
        c_sld = keep[key]._element.cSld
        c_sld.insert(0, parse_xml(f'<p:bg xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="{ns["a"]}">'
                                  '<p:bgPr><a:solidFill><a:schemeClr val="tx2"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'))
    # Slide number on every content slide, drawn once on the layout.
    num = keep["content"].shapes._spTree
    num.append(parse_xml(
        f'<p:sp xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="{ns["a"]}"><p:nvSpPr>'
        '<p:cNvPr id="90" name="Page number"/><p:cNvSpPr txBox="1"/><p:nvPr userDrawn="1"/></p:nvSpPr><p:spPr><a:xfrm>'
        f'<a:off x="{Inches(11.68)}" y="{Inches(7.05)}"/><a:ext cx="{Inches(1.0)}" cy="{Inches(0.25)}"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr><p:txBody>'
        '<a:bodyPr lIns="0" tIns="0" rIns="0" bIns="0"/><a:lstStyle/><a:p><a:pPr algn="r"/>'
        '<a:fld id="{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}" type="slidenum"><a:rPr lang="en-US" sz="1100"><a:solidFill>'
        '<a:schemeClr val="accent4"/></a:solidFill></a:rPr><a:t>1</a:t></a:fld></a:p></p:txBody></p:sp>'))
    return prs, keep


# ---------------------------------------------------------------- drawing helpers
class Page:
    """One slide being drawn."""

    def __init__(self, deck: "DeckBuilder", layout: str):
        self.deck = deck
        self.slide = deck.prs.slides.add_slide(deck.layouts[layout])
        self.shapes = self.slide.shapes
        self.clicks = Clicks()

    def heading(self, title: str, topic: str = "") -> None:
        t = self.shapes.title
        _write(t.text_frame, title)
        for pt in (30, 26, 23, 20):
            if text_h(title, WIDE, pt, True) <= (0.75 if pt > 23 else 0.8):
                break
        if pt != 30:
            for r in t.text_frame.paragraphs[0].runs:
                r.font.size = Pt(pt)
        if topic and plain(topic).lower() != plain(title).lower():
            self.text(LEFT, 0.36, WIDE, 0.28, topic, 13, TEAL, bold=True, name="Topic")

    def text(self, x, y, w, h, text, pt, color=TC.TEXT_1, bold=False, align=None, anchor=MSO_ANCHOR.TOP,
             name="Text", italic=False):
        tb = self.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(max(h, 0.1)))
        tb.name = name
        _frame(tb.text_frame, anchor=anchor)
        _write(tb.text_frame, text, pt, color, bold, align, italic)
        return tb

    def box(self, x, y, w, h, fill, text="", pt=16, color=TC.TEXT_1, bold=False, align=None, line=None,
            shape=MSO_SHAPE.ROUNDED_RECTANGLE, anchor=MSO_ANCHOR.MIDDLE, inset=0.18, name="Box", radius=0.08):
        sh = self.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
        sh.name = name
        if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
            sh.adjustments[0] = min(0.5, radius / max(0.01, min(w, h)))
        _plain(sh)
        sh.fill.solid()
        sh.fill.fore_color.theme_color = fill
        if line is None:
            sh.line.fill.background()
        else:
            sh.line.color.theme_color = line
            sh.line.width = Pt(1.5)
        _frame(sh.text_frame, inset, anchor)
        if text:
            _write(sh.text_frame, text, pt, color, bold, align or PP_ALIGN.LEFT)
        return sh

    def badge(self, x, y, n, size=0.42, fill=TEAL):
        return self.box(x, y, size, size, fill, str(n), 14, WHITE, True, PP_ALIGN.CENTER, shape=MSO_SHAPE.OVAL, inset=0,
                        name=f"Number {n}")

    def picture(self, src, x, y, w, h, alt="", frame=False):
        """Fits a picture inside the box, keeping its shape."""
        pic = self.shapes.add_picture(src, 0, 0)
        k = min(Inches(w) / pic.width, Inches(h) / pic.height)
        pic.width, pic.height = int(pic.width * k), int(pic.height * k)
        pic.left = Inches(x) + int((Inches(w) - pic.width) / 2)
        pic.top = Inches(y) + int((Inches(h) - pic.height) / 2)
        pic._element.nvPicPr.cNvPr.set("descr", alt[:400])
        if frame:
            pic.line.color.theme_color = GREY
            pic.line.width = Pt(0.75)
        return pic

    def math(self, tex, x, y, w, h, pt=24, align="left"):
        """A formula, as a picture. When it cannot be drawn, as text."""
        mp = math_picture(tex, pt, MATH_INK)
        if mp is None:
            return self.text(x, y, w, h, f"${strip_dollars(tex)}$", min(pt, 20), INK, anchor=MSO_ANCHOR.MIDDLE, name="Formula",
                             align=PP_ALIGN.CENTER if align == "center" else None)
        k = min(1.0, w / mp.width, h / mp.height)
        pw, ph = mp.width * k, mp.height * k
        px = x + (w - pw) / 2 if align == "center" else x
        pic = self.shapes.add_picture(io.BytesIO(mp.png), Inches(px), Inches(y + (h - ph) / 2), Inches(pw), Inches(ph))
        pic.name = "Formula"
        pic._element.nvPicPr.cNvPr.set("descr", f"Formula: {tex}"[:400])
        return pic

    def remember(self, text: str) -> None:
        if not text:
            return
        full = f"**Remember:** {text}"
        for pt in (17, 15, 14, 13):
            if text_h(full, WIDE - 0.5, pt) <= STRIP_H - 0.06:
                break
        self.clicks.add(self.box(LEFT, STRIP_Y, WIDE, STRIP_H, SAND, full, pt, INK, inset=0.25, name="Remember"), kind="left")

    def finish(self, spec: dict) -> None:
        sld = self.slide._element
        if self.clicks.steps:
            sld.append(parse_xml(timing_xml(self.clicks)))
        fade = parse_xml('<p:transition xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" spd="med">'
                         '<p:fade/></p:transition>')
        timing = sld.find(qn("p:timing"))
        if timing is not None:
            timing.addprevious(fade)
        else:
            sld.append(fade)
        notes = notes_text(spec, len(self.clicks.steps))
        if notes:
            self.slide.notes_slide.notes_text_frame.text = notes


def _plain(sh) -> None:
    """Takes off the shadow and outline that the theme would add."""
    style = sh._element.find(qn("p:style"))
    if style is not None:
        sh._element.remove(style)


def _frame(tf, inset: float = 0.0, anchor=MSO_ANCHOR.TOP) -> None:
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(inset)
    tf.margin_top = tf.margin_bottom = Inches(min(inset, 0.06))
    tf.vertical_anchor = anchor


def _write(tf, text, pt=None, color=None, bold=False, align=None, italic=False) -> None:
    for i, para in enumerate((text or "").split("\n")):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        if align is not None:
            p.alignment = align
        for run in rich(para):
            _add_run(p, run, pt, color, bold, italic)


_BAD_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _add_run(p, run: Run, pt, color, bold, italic) -> None:
    r = p.add_run()
    r.text = _BAD_XML.sub("", run.text)
    if pt:
        r.font.size = Pt(pt * 0.95 if run.code else pt)
    if bold or run.bold:
        r.font.bold = True
    if italic or run.italic:
        r.font.italic = True
    if color is not None:
        r.font.color.theme_color = color
    if run.code:
        r.font.name = MONO
    if run.level:
        r._r.get_or_add_rPr().set("baseline", "30000" if run.level > 0 else "-25000")


def notes_text(spec: dict, clicks: int) -> str:
    """Speaker notes: what to say, an example, the usual mistake and a question for the class."""
    out = []
    if clicks and not spec.get("continued"):
        out.append(f"Clicks on this slide: {clicks}")
    for key, head in (("say", "EXPLANATION"), ("example", "EXAMPLE"), ("mistake", "COMMON MISTAKE")):
        if spec.get(key):
            out.append(f"{head}\n{plain_lines(spec[key])}")
    if spec.get("ask"):
        q, _, a = spec["ask"].partition(" :: ")
        out.append(f"ASK THE CLASS\n{plain(q)}" + (f"\nAnswer: {plain(a)}" if a.strip() else ""))
    details = [f"{plain(n['label'])}: {plain(n['note'])}" for n in spec.get("nodes", []) if n.get("note")]
    if details:
        out.append("EACH STEP\n" + "\n".join(details))
    return _BAD_XML.sub("", "\n\n".join(out))


def plain_lines(text: str) -> str:
    return "\n".join(plain(l) for l in text.split("\n"))


# ---------------------------------------------------------------- diagram layout
@dataclass
class Rect:
    x: float
    y: float
    w: float
    h: float

    @property
    def cx(self): return self.x + self.w / 2

    @property
    def cy(self): return self.y + self.h / 2

    @property
    def r(self): return self.x + self.w

    @property
    def b(self): return self.y + self.h


def layers_of(ids: list[str], edges: list[tuple[str, str]]) -> list[list[str]]:
    """Puts each box one step after the boxes that lead to it. Arrows that go back are ignored here."""
    out = {i: [b for a, b in edges if a == i and b != i] for i in ids}
    state: dict[str, int] = {}
    back: set[tuple[str, str]] = set()

    def visit(a: str) -> None:
        state[a] = 1
        for b in out[a]:
            if state.get(b) == 1:
                back.add((a, b))
            elif b not in state:
                visit(b)
        state[a] = 2
    for i in ids:
        if i not in state:
            visit(i)
    level = {i: 0 for i in ids}
    for _ in ids:
        for a in ids:
            for b in out[a]:
                if (a, b) not in back and level[b] < level[a] + 1:
                    level[b] = level[a] + 1
    rows: list[list[str]] = [[] for _ in range(max(level.values(), default=0) + 1)]
    for i in ids:
        rows[level[i]].append(i)
    place: dict[str, float] = {}
    for row in rows:
        def mid(i):
            before = [place[a] for a, b in edges if b == i and a in place]
            return sum(before) / len(before) if before else 0.5
        row.sort(key=mid)
        for k, i in enumerate(row):
            place[i] = (k + 0.5) / len(row)
    return rows


def _hits(points, rects) -> bool:
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        lo_x, hi_x, lo_y, hi_y = min(x1, x2), max(x1, x2), min(y1, y2), max(y1, y2)
        for r in rects:
            if hi_x > r.x + 0.02 and lo_x < r.r - 0.02 and hi_y > r.y + 0.02 and lo_y < r.b - 0.02:
                return True
    return False


def route(a: Rect, b: Rect, others: list[Rect], area: Rect, lane: int, loop: bool = False) -> list[tuple[float, float]]:
    """A path of straight pieces from box a to box b that does not cross other boxes."""
    tries = []
    if b.x > a.r + 0.1 or b.r < a.x - 0.1:
        fwd = b.x > a.r
        s, e = (a.r, b.x) if fwd else (a.x, b.r)
        step = 0.22 if fwd else -0.22
        for mx in ((s + e) / 2, e - step, s + step):
            tries.append([(s, a.cy), (mx, a.cy), (mx, b.cy), (e, b.cy)])
    if b.y > a.b + 0.1 or b.b < a.y - 0.1:
        down = b.y > a.b
        s, e = (a.b, b.y) if down else (a.y, b.b)
        step = 0.16 if down else -0.16
        vert = []
        for my in ((s + e) / 2, e - step, s + step):
            vert.append([(a.cx, s), (a.cx, my), (b.cx, my), (b.cx, e)])
        tries = vert + tries if abs(a.cx - b.cx) < 0.05 else tries + vert
    direct = [pts for pts in tries if not _hits(pts, others)]
    if direct and not loop:
        return _tidy(direct[0])
    off = 0.2 + 0.16 * lane
    low = max(r.b for r in [a, b, *others]) + off
    high = min(r.y for r in [a, b, *others]) - off
    shift = 0.18 * (lane + 1)
    ways = [[(a.cx + shift, a.b), (a.cx + shift, low), (b.cx - shift, low), (b.cx - shift, b.b)],
            [(a.cx + shift, a.y), (a.cx + shift, high), (b.cx - shift, high), (b.cx - shift, b.y)]]
    for pts in ways:
        if not _hits(pts, [a, b, *others]) and area.y - 0.05 <= pts[1][1] <= area.b + 0.1:
            return _tidy(pts)
    if direct:
        return _tidy(direct[0])
    side = max(r.r for r in [a, b, *others]) + off
    return _tidy([(a.r, a.cy + 0.1), (side, a.cy + 0.1), (side, b.cy - 0.1), (b.r, b.cy - 0.1)])


def _tidy(pts):
    out = [pts[0]]
    for p in pts[1:]:
        if abs(p[0] - out[-1][0]) > 0.02 or abs(p[1] - out[-1][1]) > 0.02:
            out.append(p)
    # Drop middle points that lie on a straight line.
    keep = [out[0]]
    for i in range(1, len(out) - 1):
        (x0, y0), (x1, y1), (x2, y2) = keep[-1], out[i], out[i + 1]
        if not ((abs(x0 - x1) < 0.02 and abs(x1 - x2) < 0.02) or (abs(y0 - y1) < 0.02 and abs(y1 - y2) < 0.02)):
            keep.append(out[i])
    return keep + out[-1:]


# ---------------------------------------------------------------- the deck
class DeckBuilder:
    def __init__(self, base: Path):
        self.base = Path(base)
        self.prs, self.layouts = _new_presentation()
        self.sections = 0

    def build(self, slides: list[dict], title: str, out: Path) -> int:
        self.prs.core_properties.title = title
        self.prs.core_properties.author = ""
        for spec in slides:
            getattr(self, "draw_" + spec["type"])(spec)
        self.prs.save(str(out))
        return len(self.prs.slides)

    # ------------------------------------------------ simple slides
    def draw_cover(self, s: dict) -> None:
        p = Page(self, "cover")
        _write(p.shapes.title.text_frame, s["title"])
        size = next((z for z in (46, 40, 34, 28) if text_h(s["title"], 10.8, z, True) <= 1.9), 24)
        for r in p.shapes.title.text_frame.paragraphs[0].runs:
            r.font.size = Pt(size)
        _write(p.slide.placeholders[1].text_frame, s.get("text", ""))
        p.finish(s)

    def draw_section(self, s: dict) -> None:
        self.sections += 1
        p = Page(self, "section")
        _write(p.shapes.title.text_frame, s["title"])
        size = next((z for z in (40, 34, 28) if text_h(s["title"], 9.2, z, True) <= 1.5), 24)
        for r in p.shapes.title.text_frame.paragraphs[0].runs:
            r.font.size = Pt(size)
        sub = p.slide.placeholders[1]
        if s.get("text"):
            _write(sub.text_frame, s["text"], next((z for z in (20, 18, 16) if text_h(s["text"], 9.2, z) <= 1.6), 14))
        else:
            sub._element.getparent().remove(sub._element)
        p.text(1.0, 2.75, 2.0, 1.5, str(self.sections), 88, SAND, True, name="Part number", anchor=MSO_ANCHOR.BOTTOM)
        p.finish(s)

    def draw_agenda(self, s: dict) -> None:
        items = s["items"]
        per = 10
        for k in range(0, len(items), per):
            page = items[k:k + per]
            p = Page(self, "content")
            p.heading(s["title"])
            cols = 2 if len(page) > 5 else 1
            rows = -(-len(page) // cols)
            cw = (WIDE - 0.5 * (cols - 1)) / cols
            rh = min(1.05, (6.6 - TOP) / rows)
            for i, t in enumerate(page):
                x, y = LEFT + (i // rows) * (cw + 0.5), TOP + (i % rows) * rh
                p.badge(x, y + (rh - 0.46) / 2, k + i + 1, 0.46)
                pt = next((z for z in (24, 20, 18, 16) if text_h(t, cw - 0.8, z) <= rh - 0.05), 14)
                p.text(x + 0.7, y, cw - 0.7, rh, t, pt, INK, anchor=MSO_ANCHOR.MIDDLE, name="Topic")
            p.finish(s if k == 0 else {})

    def draw_words(self, s: dict) -> None:
        """Terms and meanings, to look things up. Nothing is hidden behind clicks here."""
        rows, page, y = s["rows"], None, 0.0
        shown = 0
        for term, meaning in rows:
            h = max(text_h(term, 3.2, 16, True), text_h(meaning, 8.4, 15)) + 0.17
            if page is None or y + h > 6.85:
                if page is not None:
                    page.finish(s if shown <= 1 else {})
                page = Page(self, "content")
                page.heading(s["title"] + (" (continued)" if shown else ""))
                shown, y = shown + 1, TOP - 0.05
            page.text(LEFT, y, 3.3, h, term, 16, TEAL, True, name="Word")
            page.text(LEFT + 3.55, y, 8.48, h, meaning, 15, name="Meaning")
            y += h
        if page is not None:
            page.finish(s if shown == 1 else {})

    # ------------------------------------------------ ideas
    def draw_concept(self, s: dict) -> None:
        img = s.get("image")
        pts = s["points"]
        if img and not pts:
            p = Page(self, "content")
            p.heading(s["title"], s.get("topic", ""))
            p.picture(str(self.base / img), LEFT, 1.6, WIDE, 5.25 if not s.get("remember") else 4.6, s["title"], True)
            p.remember(s.get("remember", ""))
            return p.finish(s)
        heads = any(q["head"] for q in pts)
        tw = 5.7 if img else (WIDE - 3.75 if heads else WIDE - 0.75)

        def height(q, hp, tp):
            if img:
                return text_h(q["head"], 5.7, hp, True) + text_h(q["text"], 5.7, tp) + 0.04
            left = text_h(q["head"], 3.35, hp, True) if heads else 0.42
            return max(left, text_h(q["text"], tw, tp))
        room = BOTTOM - TOP
        for hp, tp, gap in ((23, 21, 0.4), (21, 19, 0.3), (20, 18, 0.26), (18, 16, 0.22), (17, 15, 0.18), (16, 14, 0.14)):
            hs = [height(q, hp, tp) for q in pts]
            if sum(hs) + gap * (len(pts) - 1) <= room:
                break
        else:
            if len(pts) > 1:
                return self._split(s, "points", self._cut(hs, gap, room))
        p = Page(self, "content")
        p.heading(s["title"], s.get("topic", ""))
        spare = room - sum(hs)
        gap = min(0.75, max(0.1, spare / max(1, len(pts))))
        y = TOP + (0.1 if spare > 1 else 0)
        if img:
            p.picture(str(self.base / img), 6.85, TOP, RIGHT - 6.85, BOTTOM - TOP, s["title"], True)
        for i, (q, h) in enumerate(zip(pts, hs)):
            if img:
                hh = text_h(q["head"], 5.7, hp, True)
                a = p.text(LEFT, y, 5.8, hh, q["head"], hp, TEAL, True, name=f"Point {i + 1}") if q["head"] else None
                b = p.text(LEFT, y + hh + (0.04 if q["head"] else 0), 5.8, h - hh, q["text"], tp, name=f"Detail {i + 1}") if q["text"] else None
                p.clicks.add(a, b)
            else:
                rule = None
                if i:
                    rule = p.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(LEFT), Inches(y - gap / 2), Inches(RIGHT),
                                                  Inches(y - gap / 2))
                    rule.line.color.theme_color = PALE
                    rule.line.width = Pt(1.5)
                    rule.name = f"Line {i}"
                    _plain(rule)
                if heads:
                    a = p.text(LEFT, y, 3.45, h, q["head"], hp, TEAL, True, name=f"Point {i + 1}") if q["head"] else None
                    b = p.text(LEFT + 3.75, y, tw, h, q["text"], tp, name=f"Detail {i + 1}") if q["text"] else None
                else:
                    a = p.badge(LEFT, y - 0.04, i + 1)
                    b = p.text(LEFT + 0.75, y, tw, h, q["text"], tp, name=f"Detail {i + 1}")
                p.clicks.add(a, b, rule)
            y += h + gap
        p.remember(s.get("remember", ""))
        p.finish(s)

    @staticmethod
    def _cut(hs: list[float], gap: float, room: float) -> int:
        used, n = 0.0, 0
        for h in hs:
            if n and used + h > room:
                break
            used += h + gap
            n += 1
        # Even halves read better than a full slide and a nearly empty one.
        return min(n, -(-len(hs) // 2)) if len(hs) <= 2 * n else n

    def _split(self, s: dict, key: str, n: int) -> None:
        """Too much for one slide: carry on with the rest on the next one."""
        first = {**s, key: s[key][:n], "remember": "", "final": ""}
        rest = {**s, key: s[key][n:], "continued": True, "say": "", "example": "", "mistake": "", "ask": "",
                "problem": "", "first": s.get("first", 1) + n}
        if not s["title"].endswith("(continued)"):
            rest["title"] = s["title"].strip() + " (continued)"
        draw = getattr(self, "draw_" + s["type"])
        draw(first)
        draw(rest)

    # ------------------------------------------------ diagrams
    def draw_diagram(self, s: dict) -> None:
        nodes = s["nodes"]
        ids = [n["id"] for n in nodes]
        by_id = {n["id"]: n for n in nodes}
        edges = [e for e in s["edges"] if e["a"] in by_id and e["b"] in by_id and e["a"] != e["b"]]
        rows = layers_of(ids, [(e["a"], e["b"]) for e in edges])
        widest = max(len(r) for r in rows)
        labels = max((text_len(e["label"], 13) for e in edges), default=0)
        loops = any(ids.index(e["b"]) < ids.index(e["a"]) for e in edges) or len(edges) >= len(nodes)
        area = Rect(LEFT, TOP, WIDE, (BOTTOM if s.get("remember") else 6.75) - TOP)
        inner = area.h - (0.7 if loops else 0.0)

        def fit(bw, bh):
            for lp, np_ in ((19, 15), (17, 14), (16, 13), (15, 12), (17, 0), (15, 0), (13, 0), (12, 0)):
                need = [text_h(n["label"], bw - 0.3, lp, True) + (text_h(n["note"], bw - 0.3, np_) + 0.06 if np_ and n["note"] else 0)
                        + 0.24 for n in nodes]
                if max(need) <= bh:
                    return lp, np_, min(bh, max(max(need), 0.75))
            return 11, 0, bh

        rects: dict[str, Rect] = {}
        level = {i: k for k, row in enumerate(rows) for i in row}
        if len(rows) <= 5 and widest <= 8:               # left to right
            gap = min(1.7, max(0.65, labels + 0.35))
            bw = min(3.3, (area.w - gap * (len(rows) - 1)) / len(rows))
            vg = 0.3 if widest <= 4 else 0.12
            lp, np_, bh = fit(bw, (inner - vg * (widest - 1)) / widest)
            x = area.x + (area.w - bw * len(rows) - gap * (len(rows) - 1)) / 2
            for row in rows:
                pitch = min((inner + vg) / len(row), bh + 0.7)
                top = area.y + (area.h - (pitch * len(row) - (pitch - bh))) / 2
                for k, i in enumerate(row):
                    rects[i] = Rect(x, top + k * pitch, bw, bh)
                x += bw + gap
        elif widest > 1 and (len(rows) > 6 or widest > 5):
            # Too tangled to follow as a drawing. The same content reads better as points.
            return self.draw_concept({**s, "type": "concept", "nodes": [], "points": [{"head": n["label"], "text": n["note"]} for n in nodes]})
        elif len(rows) <= 6 and widest <= 5:             # top to bottom
            vg = 0.42 if labels else 0.32
            hg = 0.4
            bw = min(4.2, (area.w - hg * (widest - 1)) / widest)
            lp, np_, bh = fit(bw, (area.h - vg * (len(rows) - 1)) / len(rows))
            y = area.y + (area.h - bh * len(rows) - vg * (len(rows) - 1)) / 2
            for row in rows:
                pitch = bw + (hg if len(row) > 1 else 0) + (0.6 if 1 < len(row) < 4 and bw * len(row) + 2 < area.w else 0)
                left = area.x + (area.w - (pitch * len(row) - (pitch - bw))) / 2
                for k, i in enumerate(row):
                    rects[i] = Rect(left + k * pitch, y, bw, bh)
                y += bh + vg
        else:                                            # a long chain: rows that turn at each end
            per = 4 if len(nodes) <= 12 else 5
            lines = -(-len(nodes) // per)
            gap, vg = max(0.65, min(1.2, labels + 0.3)), 0.5
            bw = (area.w - gap * (per - 1)) / per
            lp, np_, bh = fit(bw, (inner - vg * (lines - 1)) / lines)
            order = [i for row in rows for i in row]
            top = area.y + (area.h - bh * lines - vg * (lines - 1)) / 2
            for k, i in enumerate(order):
                r, c = divmod(k, per)
                c = per - 1 - c if r % 2 else c
                rects[i] = Rect(area.x + c * (bw + gap), top + r * (bh + vg), bw, bh)

        p = Page(self, "content")
        p.heading(s["title"], s.get("topic", ""))
        drawn: dict[str, object] = {}
        paths, lane = {}, 0
        for k, e in enumerate(edges):
            others = [r for i, r in rects.items() if i not in (e["a"], e["b"])]
            pts = route(rects[e["a"]], rects[e["b"]], others, area, lane, level[e["b"]] <= level[e["a"]])
            if len(pts) == 4 and pts[1][1] == pts[2][1] and level[e["b"]] <= level[e["a"]]:
                lane += 1
            paths[k] = pts
        # Boxes first, so arrows can hold on to them. The clicks set the order of appearance.
        for n in nodes:
            r = rects[n["id"]]
            ask = n["label"].rstrip().endswith("?")
            sh = p.box(r.x, r.y, r.w, r.h, SAND if ask else PALE, "", line=AMBER if ask else TEAL, inset=0.13,
                       name=f"Box: {plain(n['label'])}"[:60], radius=0.1)
            _write(sh.text_frame, n["label"], lp, INK, True, PP_ALIGN.CENTER)
            if np_ and n["note"]:
                para = sh.text_frame.add_paragraph()
                para.alignment = PP_ALIGN.CENTER
                para.space_before = Pt(4)
                for run in rich(n["note"]):
                    _add_run(para, run, np_, TC.TEXT_1, False, False)
            drawn[n["id"]] = sh
        arrows = {k: self._arrow(p, pts, drawn[edges[k]["a"]], drawn[edges[k]["b"]]) for k, pts in paths.items()}
        tags = {k: self._edge_label(p, edges[k]["label"], paths[k], rects) for k in paths if edges[k]["label"]}
        seen: set[str] = set()
        for n in nodes:
            seen.add(n["id"])
            new = [k for k, e in enumerate(edges) if n["id"] in (e["a"], e["b"]) and e["a"] in seen and e["b"] in seen]
            first = True
            for k in new:
                (x1, y1), (x2, y2) = paths[k][0], paths[k][-1]
                kind = ("left" if x2 > x1 else "right") if abs(x2 - x1) >= abs(y2 - y1) else ("top" if y2 > y1 else "bottom")
                p.clicks.add(arrows[k], tags.get(k), kind=kind, new=first)
                first = False
            p.clicks.add(drawn[n["id"]], delay=0 if first else 350, new=first)
        p.remember(s.get("remember", ""))
        p.finish(s)

    @staticmethod
    def _arrow(p: Page, pts, a, b):
        if len(pts) == 2:
            (x1, y1), (x2, y2) = pts
            ln = p.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
            # Sides of a box in PowerPoint: 0 top, 1 left, 2 bottom, 3 right. Gluing keeps the arrow on when a box moves.
            flat = abs(x2 - x1) >= abs(y2 - y1)
            sides = ((3, 1) if x2 > x1 else (1, 3)) if flat else ((2, 0) if y2 > y1 else (0, 2))
            pr = ln._element.nvCxnSpPr.cNvCxnSpPr
            for tag, sh, side in (("a:stCxn", a, sides[0]), ("a:endCxn", b, sides[1])):
                el = etree.SubElement(pr, qn(tag))
                el.set("id", str(sh.shape_id))
                el.set("idx", str(side))
        else:
            fb = p.shapes.build_freeform(Inches(pts[0][0]), Inches(pts[0][1]), scale=1.0)
            fb.add_line_segments([(Inches(x), Inches(y)) for x, y in pts[1:]], close=False)
            ln = fb.convert_to_shape()
            ln.fill.background()
        _plain(ln)
        ln.name = "Arrow"
        ln.line.color.theme_color = GREY
        ln.line.width = Pt(2.25)
        ln.line._get_or_add_ln().append(parse_xml(
            '<a:tailEnd xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" type="triangle" w="med" len="med"/>'))
        return ln

    @staticmethod
    def _edge_label(p: Page, label: str, pts, rects):
        x1, y1, x2, y2 = max(((a[0], a[1], b[0], b[1]) for a, b in zip(pts, pts[1:])),
                             key=lambda q: abs(q[2] - q[0]) + abs(q[3] - q[1]))
        flat = abs(x2 - x1) > abs(y2 - y1)
        w = text_len(label, 13) + 0.12
        if flat and len(pts) == 2:
            w = min(w, abs(x2 - x1) - 0.22)
        w = max(0.45, min(w, 1.9))
        h = text_h(label, w, 13, True) + 0.05
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        if flat and len(pts) == 2:
            cy -= h / 2 + 0.05            # above the arrow, so the arrow stays whole
        tb = p.box(cx - w / 2, cy - h / 2, w, h, WHITE, label, 13, AMBER, True, PP_ALIGN.CENTER, shape=MSO_SHAPE.RECTANGLE,
                   inset=0, name=f"Label: {plain(label)}"[:60])
        return tb

    # ------------------------------------------------ maths
    def draw_formula(self, s: dict) -> None:
        syms = s["symbols"]
        if len(syms) > 8:
            return self._split(s, "symbols", 8)
        p = Page(self, "content")
        p.heading(s["title"], s.get("topic", ""))
        big = 38 if syms else 54
        mp = math_picture(s["math"], big, MATH_INK)
        ph = min(1.75, max(1.1, (mp.height if mp else 0.6) + 0.5)) if syms else 2.8
        panel = p.box(LEFT, TOP, WIDE, ph, PALE, name="Formula panel")
        pic = p.math(s["math"], LEFT + 0.4, TOP + 0.15, WIDE - 0.8, ph - 0.3, big, "center")
        p.clicks.add(panel, pic)
        y = TOP + ph + 0.2
        if s.get("text"):
            pt = next((z for z in (21, 19, 17, 15) if text_h(s["text"], WIDE, z) <= 0.95), 14)
            h = text_h(s["text"], WIDE, pt)
            p.clicks.add(p.text(LEFT, y, WIDE, h, s["text"], pt, INK, name="Meaning"))
            y += h + 0.25
        cols = 2 if len(syms) > 3 else 1
        cw = (WIDE - 0.5 * (cols - 1)) / cols
        per = -(-len(syms) // cols) or 1
        room = ((BOTTOM if s.get("remember") else 6.75) - y) / per
        sw = 1.5
        pt = next((z for z in (20, 18, 16, 15, 14) if all(text_h(q["text"], cw - sw - 0.1, z) + 0.12 <= room for q in syms)), 13)
        rh = min(room, 0.95)
        for i, q in enumerate(syms):
            x, yy = LEFT + (i // per) * (cw + 0.5), y + (i % per) * rh
            a = p.math(q["symbol"], x, yy, sw - 0.15, rh, 24)
            a.name = f"Symbol {i + 1}"
            b = p.text(x + sw, yy, cw - sw, rh, q["text"], pt, anchor=MSO_ANCHOR.MIDDLE, name=f"Symbol meaning {i + 1}")
            p.clicks.add(a, b)
        p.remember(s.get("remember", ""))
        p.finish(s)

    def draw_steps(self, s: dict) -> None:
        steps = s["steps"]
        y0 = 1.6
        prob_h = 0.0
        ppt = 17
        if s.get("problem"):
            ppt = next((z for z in (18, 16, 15) if text_h(s["problem"], WIDE - 0.5, z) <= 0.95), 14)
            prob_h = text_h(s["problem"], WIDE - 0.5, ppt) + 0.24
        final_h = 0.0
        if s.get("final"):
            final_h = max(0.62, text_h("**Answer:** " + s["final"], WIDE - 0.5, 18) + 0.2)
        end = 6.2 if s.get("remember") else 6.85
        room = end - y0 - (prob_h + 0.22 if prob_h else 0) - (final_h + 0.2 if final_h else 0)
        any_math = any(q["math"] for q in steps)
        tx = LEFT + 0.7
        tw = 5.5 if any_math else RIGHT - tx
        mx = tx + tw + 0.35
        for tp, mpt, gap in ((20, 26, 0.34), (18, 24, 0.24), (17, 22, 0.18), (15, 20, 0.14), (14, 18, 0.1)):
            hs = []
            for q in steps:
                m = math_picture(q["math"], mpt, MATH_INK) if q["math"] else None
                mh = min(1.0, m.height * min(1, (RIGHT - mx) / m.width)) if m else (0.45 if q["math"] else 0)
                hs.append(max(0.42, text_h(q["text"], tw if q["math"] else RIGHT - tx, tp), mh))
            if sum(hs) + gap * (len(steps) - 1) <= room:
                break
        else:
            if len(steps) > 1:
                return self._split(s, "steps", self._cut(hs, gap, room))
        p = Page(self, "content")
        p.heading(s["title"], s.get("topic", ""))
        y = y0
        if prob_h:
            p.box(LEFT, y, WIDE, prob_h, PALE, s["problem"], ppt, INK, inset=0.25, name="Problem")
            y += prob_h + 0.22
        gap = min(0.6, max(gap, (room - sum(hs)) / max(1, len(steps))))
        start = s.get("first", 1)
        for i, (q, h) in enumerate(zip(steps, hs)):
            a = p.badge(LEFT, y + (h - 0.42) / 2, start + i)
            b = p.text(tx, y, tw if q["math"] else RIGHT - tx, h, q["text"], tp, anchor=MSO_ANCHOR.MIDDLE, name=f"Step {start + i}")
            p.clicks.add(a, b)
            if q["math"]:
                p.clicks.add(p.math(q["math"], mx, y, RIGHT - mx, h, mpt), kind="left", delay=400, new=False)
            y += h + gap
        if final_h:
            p.clicks.add(p.box(LEFT, min(end - final_h, y + 0.1), WIDE, final_h, INK, "**Answer:** " + s["final"], 18, WHITE, inset=0.25,
                               name="Answer"), kind="left")
        p.remember(s.get("remember", ""))
        p.finish(s)

    # ------------------------------------------------ code
    def draw_code(self, s: dict) -> None:
        raw = s["code"].expandtabs(4).split("\n")
        longest = max(map(len, raw), default=0)
        explain = s["explain"]
        pw = WIDE if not explain else (7.4 if longest <= 66 else 8.1)
        limit = int((pw - 0.75) / (0.6 * 11 / 72))
        shown: list[tuple[int, str]] = []           # (line number, text); long lines are folded
        for i, l in enumerate(raw, 1):
            shown.append((i, l[:limit]))
            rest = l[limit:]
            while rest:
                shown.append((0, "    " + rest[:limit - 4]))
                rest = rest[limit - 4:]
        per = 19
        pages = [shown[k:k + per] for k in range(0, len(shown), per)] or [[]]
        for n, page in enumerate(pages):
            nums = {a for a, _ in page if a}
            here = [e for e in explain if e["from"] in nums]
            if n == 0:
                here = [e for e in explain if e["from"] in nums or e["from"] < 1 or e["from"] > len(raw)]
            self._code_page(s if n == 0 else {"type": "code", "title": s["title"] + " (continued)", "topic": s.get("topic", ""),
                                              "continued": True}, page, here, pw,
                            s.get("remember", "") if n == len(pages) - 1 else "")

    def _code_page(self, s, page, explain, pw, remember) -> None:
        p = Page(self, "content")
        p.heading(s["title"], s.get("topic", ""))
        room = (BOTTOM if remember else 6.8) - TOP
        longest = max((len(t) for _, t in page), default=1)
        pt = max(11, min(17, (pw - 0.75) * 72 / 0.6 / max(1, longest), room / max(1, len(page)) * 72 / 1.32))
        pt = int(pt * 2) / 2
        lh = pt * 1.32 / 72
        ph = min(room, lh * len(page) + 0.36)
        p.box(LEFT, TOP, pw, ph, PALE, name="Code panel", radius=0.1)
        y0 = TOP + 0.18
        marks = []
        for e in explain:
            ys = [i for i, (num, _) in enumerate(page) if num and e["from"] <= num <= e["to"]]
            if ys:
                marks.append(p.box(LEFT + 0.1, y0 + (ys[0] + 0.1) * lh + 0.018, pw - 0.2, (ys[-1] - ys[0] + 1) * lh - 0.035, SAND, name="Lines in focus",
                                   radius=0.05))
            else:
                marks.append(None)
        tb = p.shapes.add_textbox(Inches(LEFT + 0.58), Inches(y0), Inches(pw - 0.6), Inches(lh * len(page)))
        tb.name = "Code"
        _frame(tb.text_frame)
        nb = p.shapes.add_textbox(Inches(LEFT + 0.05), Inches(y0), Inches(0.38), Inches(lh * len(page)))
        nb.name = "Line numbers"
        _frame(nb.text_frame)
        for i, (num, line) in enumerate(page):
            for box, txt, col, al in ((tb, line, INK, None), (nb, str(num) if num else "", GREY, PP_ALIGN.RIGHT)):
                para = box.text_frame.paragraphs[0] if i == 0 else box.text_frame.add_paragraph()
                para.line_spacing = Pt(pt * 1.32)
                if al:
                    para.alignment = al
                r = para.add_run()
                r.text = _BAD_XML.sub("", txt)
                r.font.name, r.font.size = MONO, Pt(pt if box is tb else max(9, pt - 3))
                r.font.color.theme_color = col
        if explain:
            x = LEFT + pw + 0.35
            w = RIGHT - x - 0.55
            for tp in (17, 16, 15, 14, 13):
                hs = [max(0.42, text_h(e["text"], w, tp)) for e in explain]
                if sum(hs) + 0.16 * (len(hs) - 1) <= room:
                    break
            gap = min(0.4, max(0.08, (room - sum(hs)) / max(1, len(hs))))
            y = TOP
            last = None
            for i, (e, h, m) in enumerate(zip(explain, hs, marks)):
                if m is not None:
                    p.clicks.add(m, kind="left")
                    p.clicks.add(last, new=False, leaves=True)     # only the lines being explained stay marked
                    last = m
                label = f"{e['from']}" if e["from"] == e["to"] else f"{e['from']}-{e['to']}"
                b = p.box(x, y, 0.5, 0.42, TEAL, label, 12 if len(label) < 5 else 10, WHITE, True, PP_ALIGN.CENTER, inset=0,
                          name=f"Lines {label}", radius=0.1)
                p.clicks.add(b, p.text(x + 0.6, y, w, h, e["text"], tp, name=f"Explanation {i + 1}"), new=m is None,
                             delay=0 if m is None else 250)
                y += h + gap
        p.remember(remember)
        p.finish(s)

    # ------------------------------------------------ tables and questions
    def draw_compare(self, s: dict) -> None:
        cols, rows = s["columns"], s["rows"]
        n = len(cols)
        first = 2.6 if n >= 3 else WIDE / n
        ws = [first] + [(WIDE - first) / (n - 1)] * (n - 1) if n > 1 else [WIDE]
        end = 6.12 if s.get("remember") else 6.8
        for pt in (20, 18, 16, 15, 14):
            hh = max(text_h(c, w - 0.3, pt, True) for c, w in zip(cols, ws)) + 0.22
            hs = [max(text_h(c, w - 0.3, pt, i == 0) for i, (c, w) in enumerate(zip(r, ws))) + 0.22 for r in rows]
            room = end - TOP - hh
            if sum(hs) + 0.06 * len(hs) <= room:
                break
        else:
            if len(rows) > 1:
                return self._split(s, "rows", self._cut(hs, 0.06, room))
        extra = min(0.35, max(0, (room - sum(hs) - 0.06 * len(hs)) / len(hs)))
        p = Page(self, "content")
        p.heading(s["title"], s.get("topic", ""))
        x = LEFT
        for c, w in zip(cols, ws):
            p.box(x, TOP, w - 0.05, hh, INK, c, pt, WHITE, True, shape=MSO_SHAPE.RECTANGLE, inset=0.13, name="Heading")
            x += w
        y = TOP + hh + 0.06
        for r, h in zip(rows, hs):
            cells, x = [], LEFT
            for i, (c, w) in enumerate(zip(r, ws)):
                cells.append(p.box(x, y, w - 0.05, h + extra, PALE, c, pt, TEAL if i == 0 else TC.TEXT_1, i == 0,
                                   shape=MSO_SHAPE.RECTANGLE, inset=0.13, name=f"Cell: {plain(r[0])}"[:50]))
                x += w
            p.clicks.add(*cells)
            y += h + extra + 0.06
        p.remember(s.get("remember", ""))
        p.finish(s)

    def draw_question(self, s: dict) -> None:
        p = Page(self, "content")
        p.heading(s["title"], s.get("topic", ""))
        q, a = s["question"], s["answer"]
        qp = next((z for z in (28, 24, 21, 18) if text_h(q, WIDE - 1.6, z, True) <= 1.7), 16)
        qh = max(1.0, text_h(q, WIDE - 1.6, qp, True))
        mark = p.box(LEFT, TOP + 0.05, 0.95, 0.95, AMBER, "?", 38, WHITE, True, PP_ALIGN.CENTER, shape=MSO_SHAPE.OVAL, inset=0,
                     name="Question mark")
        mark.text_frame.word_wrap = False
        p.text(LEFT + 1.3, TOP, WIDE - 1.6, qh + 0.05, q, qp, INK, True, anchor=MSO_ANCHOR.MIDDLE, name="Question")
        y = TOP + qh + 0.4
        end = BOTTOM if s.get("remember") else 6.75
        ap = next((z for z in (22, 20, 18, 17, 16, 15, 14) if text_h(a, WIDE - 0.7, z) + 0.75 <= end - y), 13)
        ah = min(end - y, text_h(a, WIDE - 0.7, ap) + 0.75)
        panel = p.box(LEFT, y, WIDE, ah, PALE, name="Answer panel")
        head = p.text(LEFT + 0.35, y + 0.15, 3, 0.3, "Answer", 15, TEAL, True, name="Answer heading")
        p.clicks.add(panel, head, p.text(LEFT + 0.35, y + 0.5, WIDE - 0.7, ah - 0.6, a, ap, name="Answer"))
        p.remember(s.get("remember", ""))
        p.finish(s)


def text_len(text: str, pt: float) -> float:
    return sum(_run_w(r.text, pt, True, r.code, r.level) for r in rich(text or ""))
