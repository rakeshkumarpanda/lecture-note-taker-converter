"""The phone study pack: one HTML file with a short summary, flashcards and a quiz.

It needs no internet and loads nothing: formulas are MathML, which phone browsers
draw by themselves, and the script and styles are inside the file. It holds only the
section summaries, formulas, cards and quiz. The recording, the transcript, names and
questions from class are left out.
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

from markdown_it import MarkdownIt
from mdit_py_plugins.dollarmath import dollarmath_plugin

SAVED_AS = "phone-pack.html"


def _maths(tex: str, options: dict) -> str:
    try:
        from latex2mathml.converter import convert

        return convert(tex.strip(), display="block" if options.get("display_mode") else "inline")
    except Exception:            # a formula it cannot read is shown as it was typed
        return f"<code>{html.escape(tex)}</code>"


def _markdown() -> MarkdownIt:
    # Links and pictures are switched off, so nothing in the file can reach the internet.
    return (MarkdownIt("commonmark", {"html": False}).enable("table").disable(["link", "image", "autolink"])
            .use(dollarmath_plugin, allow_space=True, allow_digits=False, double_inline=True, renderer=_maths))


def summary_markdown(notes_md: str) -> str:
    from .study import KINDS, from_notes_only

    return from_notes_only(notes_md, KINDS["summary"])


def make_phone_pack(title: str, notes_md: str, cards: list[dict], quiz: list[dict], out_dir: Path, lang: str = "en") -> str | None:
    path = Path(out_dir) / SAVED_AS
    path.unlink(missing_ok=True)
    if not (cards or quiz):
        return None
    md = _markdown()
    block = lambda t: re.sub(r"^<p>(.*)</p>\s*$", r"\1", md.render(t or ""), flags=re.S)  # noqa: E731
    data = {
        "cards": [{"t": c["topic"], "q": block(c["q"]), "a": block(c["a"])} for c in cards],
        "quiz": [{"t": q["topic"], "q": block(q["q"]), "o": [block(o) for o in q["options"]], "r": q["answer"],
                  "w": block(q["why"])} for q in quiz],
    }
    blob = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    summary = md.render(summary_markdown(notes_md)) or "<p>This lecture has no summary.</p>"
    page = (PAGE.replace("%LANG%", f' lang="{html.escape(lang)}"' if lang else "")
            .replace("%TITLE%", html.escape(title)).replace("%SUMMARY%", summary).replace("%DATA%", blob))
    path.write_text(page, encoding="utf-8")
    return SAVED_AS


PAGE = r"""<!DOCTYPE html>
<html%LANG%>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>%TITLE%</title>
<style>
:root { color-scheme: light dark; --bg:#f6f7f9; --card:#fff; --ink:#1d1d1f; --muted:#5f6368; --line:#d5d9de; --accent:#1a66d0;
  --ok:#137333; --okbg:#e6f4ea; --bad:#b3261e; --badbg:#fce8e6; }
@media (prefers-color-scheme: dark) { :root { --bg:#15171a; --card:#212428; --ink:#eceef0; --muted:#a6adb5; --line:#3c4147;
  --accent:#8ab4f8; --ok:#81c995; --okbg:#1e3626; --bad:#f2a59e; --badbg:#442726; } }
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink); font: 17px/1.5 system-ui, "Segoe UI", Roboto, sans-serif; }
header { padding: 14px 16px 8px; max-width: 680px; margin: 0 auto; }
h1 { font-size: 1.15rem; margin: 0; overflow-wrap: anywhere; }
nav { position: sticky; top: 0; z-index: 1; background: var(--bg); border-bottom: 1px solid var(--line); }
nav div { display: flex; max-width: 680px; margin: 0 auto; }
nav button { flex: 1; min-height: 48px; border: 0; border-bottom: 3px solid transparent; background: none; color: var(--muted); font: inherit; }
nav button[aria-selected=true] { color: var(--accent); border-color: var(--accent); font-weight: 600; }
main { max-width: 680px; margin: 0 auto; padding: 16px 16px 48px; }
h2 { font-size: 1.1rem; margin: 1.4rem 0 .4rem; }
ul, ol { padding-left: 1.3rem; }
li { margin: .3rem 0; }
.box { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 16px; overflow-wrap: anywhere; }
.box math, #summary math { max-width: 100%; }
.box, #summary, .choice { overflow-x: auto; }
.topic, .count { color: var(--muted); font-size: .88rem; margin: 0 0 8px; }
.question { font-size: 1.1rem; font-weight: 600; }
.answer { margin-top: 14px; padding-top: 14px; border-top: 1px solid var(--line); }
.row { display: flex; gap: 10px; margin-top: 14px; }
.act, .choice { font: inherit; min-height: 48px; padding: 10px 14px; border-radius: 10px; border: 1px solid var(--line); background: var(--card); color: var(--ink); }
.act { flex: 1; }
.main { background: var(--accent); border-color: var(--accent); color: var(--bg); font-weight: 600; }
.choice { display: block; width: 100%; text-align: left; margin-top: 10px; }
.choice.right { border-color: var(--ok); background: var(--okbg); color: var(--ok); }
.choice.wrong { border-color: var(--bad); background: var(--badbg); color: var(--bad); }
button:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; }
table { border-collapse: collapse; } td, th { border: 1px solid var(--line); padding: 4px 8px; }
pre { overflow-x: auto; }
[hidden] { display: none !important; }
</style>
</head>
<body>
<header><h1>%TITLE%</h1></header>
<nav><div role="tablist">
<button role="tab" id="t-summary" aria-controls="summary">Summary</button>
<button role="tab" id="t-cards" aria-controls="cards">Cards</button>
<button role="tab" id="t-quiz" aria-controls="quiz">Quiz</button>
</div></nav>
<main>
<section id="summary" role="tabpanel" aria-labelledby="t-summary">%SUMMARY%</section>
<section id="cards" role="tabpanel" aria-labelledby="t-cards" hidden></section>
<section id="quiz" role="tabpanel" aria-labelledby="t-quiz" hidden></section>
</main>
<script type="application/json" id="data">%DATA%</script>
<script>
(function () {
  'use strict';
  var data = JSON.parse(document.getElementById('data').textContent);
  var tabs = ['summary', 'cards', 'quiz'];
  function el(tag, cls, html) { var e = document.createElement(tag); if (cls) e.className = cls; if (html !== undefined) e.innerHTML = html; return e; }
  function text(tag, cls, words) { var e = el(tag, cls); e.textContent = words; return e; }
  function button(words, cls, fn) { var b = text('button', cls, words); b.type = 'button'; b.onclick = fn; return b; }
  function shuffle(list) {
    var a = list.slice();
    for (var i = a.length - 1; i > 0; i--) { var j = Math.floor(Math.random() * (i + 1)); var t = a[i]; a[i] = a[j]; a[j] = t; }
    return a;
  }
  function open(name) {
    tabs.forEach(function (t) {
      document.getElementById(t).hidden = t !== name;
      document.getElementById('t-' + t).setAttribute('aria-selected', String(t === name));
    });
    window.scrollTo(0, 0);
  }
  tabs.forEach(function (t) { document.getElementById('t-' + t).onclick = function () { open(t); }; });

  // One round of cards or questions. Missed ones can be tried again until none are left.
  function round(name, all, list, show) {
    var box = document.getElementById(name), at = 0, missed = [];
    if (!all.length) { box.replaceChildren(text('p', '', 'There are none for this lecture.')); return; }
    function next(right) {
      if (right !== undefined) { if (!right) missed.push(list[at]); at++; }
      if (at < list.length) {
        var item = list[at], card = el('div', 'box');
        if (item.t) card.append(text('p', 'topic', item.t));
        card.append(el('div', 'question', item.q));
        box.replaceChildren(text('p', 'count', (at + 1) + ' of ' + list.length), card);
        show(item, card, box, next);
      } else {
        var end = el('div', 'box'), row = el('div', 'row');
        end.append(text('div', 'question', (list.length - missed.length) + ' of ' + list.length + ' right'));
        end.append(text('p', '', missed.length ? 'Try the ones you missed again.' : 'You got all of them.'));
        if (missed.length) row.append(button('Practise ' + missed.length + ' missed', 'act main', function () { round(name, all, shuffle(missed), show); }));
        row.append(button('Start again', 'act', function () { round(name, all, shuffle(all), show); }));
        end.append(row);
        box.replaceChildren(end);
      }
      if (right !== undefined) window.scrollTo(0, 0);
    }
    next();
  }
  round('cards', data.cards, data.cards, function (item, card, box, next) {
    var row = el('div', 'row');
    row.append(button('Show answer', 'act main', function () {
      card.append(el('div', 'answer', item.a));
      row.replaceChildren(button('Missed it', 'act', function () { next(false); }), button('Got it', 'act main', function () { next(true); }));
    }));
    box.append(row);
  });
  round('quiz', data.quiz, data.quiz, function (item, card, box, next) {
    var order = shuffle(item.o.map(function (_, i) { return i; }));
    var buttons = order.map(function (i) {
      var b = button('', 'choice', function () {
        var right = i === item.r;
        buttons.forEach(function (other, k) { other.disabled = true; if (order[k] === item.r) other.classList.add('right'); });
        if (!right) b.classList.add('wrong');
        var note = el('div', 'answer');
        note.setAttribute('role', 'status');
        note.append(text('strong', '', right ? 'Right.' : 'Not right. The right answer is marked in green.'));
        if (item.w) note.append(el('div', '', item.w));
        var row = el('div', 'row');
        row.append(button('Next', 'act main', function () { next(right); }));
        box.append(note, row);
        row.scrollIntoView({ block: 'nearest' });
      });
      b.innerHTML = item.o[i];
      return b;
    });
    buttons.forEach(function (b) { box.append(b); });
  });
  open('summary');
})();
</script>
</body>
</html>
"""
