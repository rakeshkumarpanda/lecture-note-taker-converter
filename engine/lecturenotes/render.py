"""Markdown to a print-ready HTML page with formulas (KaTeX) and diagrams (Mermaid).

The desktop app prints that page to PDF with Chromium. The page sets
window.__notesReady = true once every formula and diagram has been drawn.
"""
from __future__ import annotations

import html
import re
import shutil
from pathlib import Path

from markdown_it import MarkdownIt
from mdit_py_plugins.dollarmath import dollarmath_plugin

CDN = {
    "katex_css": "https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css",
    "katex_js": "https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js",
    "mermaid_js": "https://cdn.jsdelivr.net/npm/mermaid@11.4.1/dist/mermaid.min.js",
}

LOCAL = {
    "katex_css": "vendor/katex/katex.min.css",
    "katex_js": "vendor/katex/katex.min.js",
    "mermaid_js": "vendor/mermaid.min.js",
}

CSS = r"""
:root { --ink:#1d1d1f; --muted:#5f6368; --line:#dadce0; --accent:#1a73e8; --soft:#f3f6fb; }
* { box-sizing: border-box; }
html { font-size: 15px; }
body { font-family: "Segoe UI", -apple-system, "Helvetica Neue", Arial, sans-serif; color: var(--ink);
       line-height: 1.6; max-width: 860px; margin: 0 auto; padding: 32px 40px 64px; background: #fff; }
h1 { font-size: 2rem; line-height: 1.25; margin: 0 0 .25rem; }
h2 { font-size: 1.45rem; margin: 2.2rem 0 .6rem; padding-bottom: .3rem; border-bottom: 2px solid var(--accent);
     break-after: avoid; }
h3 { font-size: 1.12rem; margin: 1.5rem 0 .4rem; color: #174ea6; break-after: avoid; }
h4 { font-size: 1rem; margin: 1.2rem 0 .3rem; }
p, li { orphans: 3; widows: 3; }
ul, ol { padding-left: 1.4rem; }
li { margin: .15rem 0; }
a { color: var(--accent); text-decoration: none; word-break: break-word; }
img { max-width: 100%; max-height: 460px; width: auto; height: auto; display: block; margin: .8rem auto; border: 1px solid var(--line);
      border-radius: 6px; break-inside: avoid; }
blockquote { margin: .8rem 0; padding: .5rem .9rem; background: var(--soft); border-left: 4px solid var(--accent);
             border-radius: 4px; color: #333; }
code { font-family: "Cascadia Code", Consolas, Menlo, monospace; font-size: .88em; background: #f1f3f4;
       padding: .1em .3em; border-radius: 3px; }
pre { background: #f6f8fa; border: 1px solid var(--line); border-radius: 6px; padding: .8rem 1rem; overflow-x: auto;
      white-space: pre-wrap; word-break: break-word; break-inside: avoid; }
pre code { background: none; padding: 0; font-size: .85rem; }
pre.mermaid { background: #fff; border: 1px solid var(--line); text-align: center; white-space: pre; }
table { border-collapse: collapse; width: 100%; margin: .8rem 0; font-size: .93rem; break-inside: auto; }
th, td { border: 1px solid var(--line); padding: .4rem .6rem; text-align: left; vertical-align: top; }
th { background: var(--soft); }
tr { break-inside: avoid; }
details { border: 1px solid var(--line); border-radius: 6px; padding: .4rem .8rem; margin: .6rem 0; background: #fcfcfd; }
summary { cursor: pointer; font-weight: 600; color: #174ea6; }
.math.block { overflow-x: auto; margin: .8rem 0; text-align: center; }
.meta { color: var(--muted); margin-bottom: 1.4rem; }
nav.toc { background: var(--soft); border-radius: 8px; padding: .8rem 1.2rem; margin: 1rem 0 1.6rem; }
nav.toc h2 { border: 0; margin: 0 0 .4rem; font-size: 1.1rem; }
nav.toc ol { margin: 0; padding-left: 1.2rem; columns: 2; column-gap: 2rem; }
.recap { background: #eef7f0; border-left: 4px solid #188038; border-radius: 4px; padding: .6rem 1rem; margin: 1.4rem 0; }
.recap h3 { margin: 0 0 .3rem; color: #137333; }
.recap ul { margin: 0; }
.math-error { color: #b3261e; font-family: monospace; }
@media print {
  body { padding: 0; max-width: none; }
  a { color: var(--ink); }
  body[data-sheet] .math.block { overflow: visible; }
  details > summary { list-style: none; }
}
"""

# The one-look sheets made from the notes. Smaller text and less space than the notes.
SHEET_CSS = {
    "summary": r"""
html { font-size: 14px; }
body { line-height: 1.45; }
h1 { font-size: 1.6rem; }
h2 { font-size: 1.2rem; margin: 1.1rem 0 .35rem; }
h3 { margin: .8rem 0 .2rem; }
p { margin: .4rem 0; }
.meta { margin-bottom: .8rem; }
ul, ol { margin: .3rem 0; }
""",
    "cheatsheet": r"""
html { font-size: 11.5px; }
body { line-height: 1.35; }
h1 { font-size: 1.6rem; }
h2 { font-size: 1.1rem; margin: .8rem 0 .3rem; padding: .15rem .5rem; border: 0; border-radius: 3px;
     background: #e8f0fe; color: #174ea6; }
h3 { font-size: 1rem; margin: .5rem 0 .15rem; }
p { margin: .25rem 0; }
.meta { margin-bottom: .6rem; }
ul, ol { margin: .2rem 0; padding-left: 1.1rem; }
li { margin: .08rem 0; }
table { margin: .4rem 0; }
th, td { padding: .15rem .35rem; overflow-wrap: anywhere; }
pre { padding: .35rem .5rem; margin: .35rem 0; }
.math.block { margin: .3rem 0; }
.cols { columns: 2; column-gap: 1.6rem; column-rule: 1px solid var(--line); }
.cols > h2:first-child { margin-top: 0; }
""",
}

SCRIPT = r"""
(function () {
  function markReady() { window.__notesReady = true; document.body.setAttribute('data-ready', '1'); }
  // Make formulas that are wider than their column smaller. The maths fonts must be
  // loaded first, because they change the width.
  function fitFormulas() {
    document.querySelectorAll('.math').forEach(function (el) {
      var block = el.classList.contains('block');
      var room = (block ? el : el.parentElement).clientWidth;
      var wide = block ? el.scrollWidth : 0;
      el.querySelectorAll('.katex-html .base').forEach(function (b) { wide = Math.max(wide, b.offsetWidth); });
      if (room && wide > room) el.style.fontSize = Math.floor(97 * room / wide) + '%';
    });
  }
  function done() {
    if (!sheet || !document.fonts) { markReady(); return; }
    document.body.offsetWidth;  // lay the page out, so the fonts it needs start loading
    document.fonts.ready.then(fitFormulas).then(markReady, markReady);
  }
  // Open every solution so the PDF shows them. The HTML view can close them again.
  if (location.search.indexOf('print=1') >= 0) {
    document.querySelectorAll('details').forEach(function (d) { d.open = true; });
  }
  // Sheets are measured at the width of the printed page, so wide formulas can be made to fit.
  var sheet = document.body.hasAttribute('data-sheet');
  if (sheet && location.search.indexOf('print=1') >= 0) {
    document.body.style.width = '670px';
    document.body.style.padding = '0';
  }
  try {
    if (window.katex) {
      document.querySelectorAll('.math').forEach(function (el) {
        var tex = el.textContent;
        try {
          katex.render(tex, el, { displayMode: el.classList.contains('block'), throwOnError: false, strict: false });
        } catch (e) { el.classList.add('math-error'); el.textContent = tex; }
      });
    }
  } catch (e) {}
  if (window.mermaid) {
    try {
      mermaid.initialize({ startOnLoad: false, securityLevel: 'strict', theme: 'neutral',
                           flowchart: { htmlLabels: false, useMaxWidth: true } });
      var nodes = document.querySelectorAll('pre.mermaid');
      var jobs = [];
      nodes.forEach(function (n, i) {
        jobs.push(mermaid.render('mmd' + i, n.textContent).then(function (r) {
          n.innerHTML = r.svg;
        }).catch(function () {
          n.outerHTML = '<pre><code>' + n.innerHTML + '</code></pre>';
        }));
      });
      Promise.all(jobs).then(done, done);
    } catch (e) { done(); }
  } else { done(); }
  setTimeout(markReady, 20000);
})();
"""


def _slug(text: str, used: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "section"
    slug, n = base, 2
    while slug in used:
        slug, n = f"{base}-{n}", n + 1
    used.add(slug)
    return slug


def markdown_to_html_body(md_text: str) -> tuple[str, list[tuple[str, str]]]:
    md = (MarkdownIt("commonmark", {"html": True, "linkify": False, "typographer": False})
          .enable("table").enable("strikethrough")
          .use(dollarmath_plugin, allow_space=True, allow_digits=False, double_inline=True))
    body = md.render(md_text)
    body = re.sub(r'<pre><code class="language-mermaid">(.*?)</code></pre>',
                  lambda m: f'<pre class="mermaid">{m.group(1)}</pre>', body, flags=re.S)
    used: set[str] = set()
    toc: list[tuple[str, str]] = []

    def add_id(m: re.Match) -> str:
        level, inner = m.group(1), m.group(2)
        plain = html.unescape(re.sub(r"<[^>]+>", "", inner))
        slug = _slug(plain, used)
        if level == "2":
            toc.append((slug, plain))
        return f'<h{level} id="{slug}">{inner}</h{level}>'
    body = re.sub(r"<h([23])>(.*?)</h\1>", add_id, body, flags=re.S)
    return body, toc


def vendor_assets(out_dir: Path, vendor_dir: Path | None) -> dict:
    """Copy KaTeX and Mermaid next to the notes so the page works offline."""
    if vendor_dir and vendor_dir.exists():
        katex = vendor_dir / "katex"
        mermaid = vendor_dir / "mermaid.min.js"
        if (katex / "katex.min.js").exists() and mermaid.exists():
            dst = out_dir / "vendor"
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(katex, dst / "katex")
            shutil.copyfile(mermaid, dst / "mermaid.min.js")
            return dict(LOCAL)
    return dict(CDN)


def box_recaps(body: str) -> str:
    """Put each section summary in a coloured box, so it is easy to find when revising."""
    return re.sub(r'(<h3 id="section-summary(?:-\d+)?">.*?</h3>.*?)(?=<h[1-3][ >]|\Z)',
                  lambda m: f'<div class="recap">{m.group(1)}</div>\n', body, flags=re.S)


def render_html(md_text: str, title: str, out_dir: Path, vendor_dir: Path | None = None, sheet: str = "",
                lang: str = "en") -> Path:
    """Writes notes.html, or summary.html / cheatsheet.html when `sheet` names one."""
    out_dir = Path(out_dir)
    body, toc = markdown_to_html_body(md_text)
    body = box_recaps(body)
    if sheet:
        toc = []
        if sheet == "cheatsheet":
            body = re.sub(r"(</h1>\s*<p><em>.*?</em></p>)(.*)", r'\1<div class="cols">\2</div>', body, count=1, flags=re.S)
    if sheet and (out_dir / "vendor" / "mermaid.min.js").exists():
        assets = dict(LOCAL)  # already copied for the notes page, which may be open now
    else:
        assets = vendor_assets(out_dir, vendor_dir)
    # Put the contents list right after the subtitle line
    toc_html = ""
    if len(toc) > 2:
        items = "".join(f'<li><a href="#{s}">{html.escape(t)}</a></li>' for s, t in toc)
        toc_html = f'<nav class="toc"><h2>Contents</h2><ol>{items}</ol></nav>'
    body = re.sub(r"(</h1>\s*<p><em>)(.*?)(</em></p>)", r'\1\2\3' + toc_html.replace("\\", "\\\\"), body, count=1, flags=re.S)
    body = body.replace("<p><em>", '<p class="meta"><em>', 1)
    lang_attr = f' lang="{html.escape(lang)}"' if lang else ""
    page = f"""<!DOCTYPE html>
<html{lang_attr}>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<link rel="stylesheet" href="{assets['katex_css']}">
<style>{CSS}{SHEET_CSS.get(sheet, '')}</style>
</head>
<body{f' data-sheet="{sheet}"' if sheet else ''}>
{body}
<script src="{assets['katex_js']}"></script>
<script src="{assets['mermaid_js']}"></script>
<script>{SCRIPT}</script>
</body>
</html>
"""
    path = out_dir / f"{sheet or 'notes'}.html"
    path.write_text(page, encoding="utf-8")
    return path
