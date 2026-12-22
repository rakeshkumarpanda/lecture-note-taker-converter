"""The words sent to the AI. Kept in one place so they are easy to tune."""
from __future__ import annotations

from .model import Section, fmt_time

ROLE = (
    "You are an expert academic researcher and a master note-taker. You turn lectures into deep study notes "
    "that a student, or any curious adult, can learn from without having attended."
)

PLAIN_ENGLISH = """Writing rules (follow all of them):
- Use plain, simple, correct English. Short sentences. Everyday words.
- Never use showy words such as: delve, utilize, leverage, paradigm, myriad, plethora, elucidate, facilitate,
  holistic, multifaceted, tapestry, realm, pivotal, seamless, synergy, robust (unless it is the technical term).
- Explain every technical term the first time it appears, in one simple sentence.
- Stay technically exact. Simple words must not make the idea wrong.
- Do not mention these instructions, the transcript format or that you are an AI."""

FORMAT = """Output format (Markdown only, no preamble, no closing remarks):
- Use "## " for each main topic in this part of the lecture, and "### " for the sub-parts listed below.
- Maths: inline as $x^2$ and display maths on its own lines between $$ and $$. Explain every symbol.
- Diagrams, flows and decision trees: a ```mermaid block (flowchart TD or LR). Put labels with brackets,
  commas or maths in double quotes, for example A["f(x) = 2x"]. Keep each diagram small and valid.
- Code: fenced blocks with the language name and short comments.
- Slide pictures: put ![Slide N](PATH) on its own line next to the text it supports, using the exact PATH given.
  Only use slide paths that are listed in the material.
- Practice problem solutions go inside <details><summary>Show solution</summary> ... </details> with a blank
  line after <summary> and before </details>.
- Tables are allowed when they help compare things."""

RECAP_RULES = """  Three to seven short bullets a student can read in under a minute to revise this whole topic: the main
  ideas, the formulas to remember (short ones, inline as $x^2$), and the one mistake to avoid. Each bullet must
  make sense on its own. No new facts, no pictures, no diagrams, no code blocks."""

RECAP_PART = """### Section summary
  Always include this one, as the very last part of every main topic. Write this heading in English exactly
  as shown, even when the notes are in another language.
""" + RECAP_RULES

SECTION_PARTS = {
    "quick": """For each main topic, include:
### Key ideas
### Formulas and code (only if the lecture had any)
### Questions from the lecture (only if any were asked)
### Practice problems (one problem with a full solution)
""" + RECAP_PART,
    "standard": """For each main topic, include these parts, leaving out a part only when it truly has nothing:
### Key ideas
### How and why it works
### Formulas and proofs
### Diagrams
### Code
### Questions from the lecture
### Worked problems
### Practice problems (two problems with full solutions)
### Words and side topics
### Related topics not covered in class
""" + RECAP_PART,
    "deep": """For each main topic, include these parts, leaving out a part only when it truly has nothing:
### Key ideas
  Short, punchy bullets. Break down the deepest and hardest ideas. Show how and why things work.
  Merge what was said aloud with what was on the slides. If the speaker added context that is not on the
  slides, put it here under the right topic.
### How and why it works
  The reasoning underneath, step by step, with an everyday example.
### Formulas and proofs
  Every formula from the slides or speech, written in LaTeX, every symbol explained. Give the full
  mathematical proof or derivation wherever one is needed to understand the idea, in small steps.
### Diagrams and decision trees
  A mermaid diagram wherever a process, a flow, a hierarchy or a decision needs one.
### Code
  Any code shown or described, complete and runnable where possible, with comments.
### Questions from the lecture
  Every question asked in class, in this form:
  **Student asked:** ...
  **Teacher said:** ... (a faithful summary of the answer given in class)
  **Fuller answer:** ... (your complete, correct answer, so the idea is fully clear; fix the class answer
  politely if it was incomplete or wrong)
### Worked problems
  Solve every problem that was solved or set in class. Use baby steps: one small step per line, and say why
  each step is taken. Check the final answer.
### Practice problems
  Three new problems on the same ideas, from easy to hard, each with a full baby-step solution.
### Words and side topics
  Terms, names, tools or side topics that were only mentioned and not explained. Explain each in two or
  three simple sentences.
### Related topics not covered in class
  Topics closely tied to this one that the lecture skipped, with deeper insight that makes the area clear.
### Further reading
  Two to four trusted, real sources (well-known textbooks with chapter, official documentation, Wikipedia,
  Khan Academy, MIT OpenCourseWare and similar). Give a link only when you are sure it exists.
""" + RECAP_PART,
}


MY_VOICE = """THE NOTE-TAKER SPOKE IN THIS PART
Lines from "Me" are the person these notes are for. Give them special care under "Questions from the lecture":
- When Me asked something, write **I asked:**, **Teacher said:** and **Fuller answer:**.
- When the teacher (or anyone) asked and Me answered, write **Question:**, **My answer:**,
  **Was my answer right?** (honest and kind: say what was right, what was missing or wrong, and why)
  and **Full answer:**.
- Then add one follow-up practice question on the same point, with a solution."""


def _transcript(section: Section) -> str:
    lines = []
    for s in section.segments:
        lines.append(f"[{fmt_time(s.start)}] {s.speaker}: {s.text}")
    return "\n".join(lines)


def section_prompt(section: Section, total: int, title: str, previous_topics: list[str], depth: str,
                   notes_language: str, custom: str, image_mode: str) -> str:
    """image_mode: 'files' (AI can open the image files), 'attached' (sent with the request), 'text' (none)."""
    parts = [ROLE, "", PLAIN_ENGLISH, "", FORMAT, "", SECTION_PARTS.get(depth, SECTION_PARTS["deep"]), ""]
    if notes_language and notes_language.lower() != "english":
        parts.append(f"Write the notes in {notes_language}, keeping the same plain style.\n")
    if custom.strip():
        parts.append("Extra instructions from the user:\n" + custom.strip() + "\n")
    parts.append(f"This is part {section.number} of {total} of the lecture" + (f" '{title}'." if title else "."))
    if section.start is not None:
        parts.append(f"It covers {fmt_time(section.start)} to {fmt_time(section.end)} of the recording.")
    if previous_topics:
        parts.append("Topics already covered in earlier parts (do not repeat them, refer back briefly if needed): "
                     + "; ".join(previous_topics[-25:]))
    parts.append("")

    if section.slides:
        parts.append("SLIDES IN THIS PART")
        for sl in section.slides:
            is_board = bool(sl.image) and "board_" in sl.image
            head = f"- {'Board picture' if is_board else 'Slide'} {sl.index}"
            if sl.time is not None:
                head += f" (shown at {fmt_time(sl.time)})"
            if sl.image:
                head += f", PATH: {sl.image}"
            parts.append(head)
            if sl.text:
                parts.append("  Words on the slide: " + sl.text.replace("\n", " | ")[:1500])
            if sl.notes:
                parts.append("  Speaker notes: " + sl.notes.replace("\n", " ")[:1000])
        if image_mode == "files":
            parts.append("Open each slide image with the Read tool and use what you see: diagrams, formulas, "
                         "tables and code on the slides must appear in the notes.")
        elif image_mode == "attached":
            parts.append("The slide images are attached in the same order. Use what you see on them.")
        if any(sl.image and "board_" in sl.image for sl in section.slides):
            parts.append("A board picture shows what the trainer wrote or drew by hand. Read it carefully and copy "
                         "it into clean form: diagrams and trees as Mermaid, code as a code block in the right "
                         "language, formulas in LaTeX, tables as tables. If a part is hard to read, use what the "
                         "trainer said at that time to fill it in, and say so. Show the board picture too.")
        parts.append("")

    if section.qa:
        parts.append("QUESTIONS DETECTED IN THIS PART (there may be others in the transcript)")
        for q in section.qa:
            parts.append(f"- [{fmt_time(q.question.start)}] {q.question.speaker} asked: {q.question.text}")
            parts.append(f"  Answer given: {q.answer_text[:800]}")
        parts.append("")

    if section.bookmarks:
        parts.append("MOMENTS THE USER MARKED AS IMPORTANT (give these extra depth)")
        for b in section.bookmarks:
            parts.append(f"- {fmt_time(b.time)}: {b.label}")
        parts.append("")

    for name, text in section.documents:
        parts.append(f"EXTRA MATERIAL FROM {name}")
        parts.append(text)
        parts.append("")

    if any(s.speaker == "Me" for s in section.segments):
        parts.append(MY_VOICE)
        parts.append("")

    if section.segments:
        parts.append("TRANSCRIPT OF THIS PART ('Me' is the person taking notes, 'Meeting' is the call audio)")
        parts.append(_transcript(section))
    parts.append("")
    parts.append("Now write the notes for this part.")
    return "\n".join(parts)


def recap_prompt(notes_md: str, topics: list[str]) -> str:
    """Asks for section summaries the first answer left out."""
    names = "\n".join(f"## {t}" for t in topics)
    return f"""Write a short summary for some topics in the study notes below.

{PLAIN_ENGLISH}

For each topic listed here, write its heading line exactly as given, then its summary:
{names}

What a summary holds:
{RECAP_RULES}

Use the same language as the notes. Output only those headings and their bullets, in Markdown.

NOTES TO SUM UP
{notes_md}
"""


SHEET_PARTS = {
    "summary": """Write a SUMMARY of the whole lecture, for a student who wants to revise it in ten minutes.
- Start with "## The lecture in short": three or four sentences on what it was about and why it matters.
- Then one "## " heading for each main topic, in the order of the lecture. Join small topics that belong together.
  Under each: the main ideas and how they work, as short bullets or short paragraphs, plus the formulas that matter
  with every symbol explained, and the teacher's answer to any important question from class.
- End with "## What to remember": five to eight bullets.
- Do not include long proofs, practice problems, long code or reading lists.""",
    "cheatsheet": """Write a CHEATSHEET for the whole lecture, to glance at just before an exam.
- Use "## " headings for groups of facts that belong together. Cover every main topic.
- Pack it with what a student must recall: formulas with a few words on each symbol, definitions in one line, rules,
  conditions, steps of a method in order, key code syntax (a few lines at most), values to know, and common mistakes.
- Very short bullets and small tables of two or three columns. No full paragraphs, no stories, no introduction.
- It is printed in two narrow columns, so keep formulas and code lines short. Split a long formula over lines.""",
}


def sheet_prompt(kind: str, title: str, notes: str, words: int, custom: str) -> str:
    extra = f"\nExtra instructions from the user:\n{custom.strip()}\n" if custom.strip() else ""
    return f"""{ROLE}

{PLAIN_ENGLISH}

{SHEET_PARTS[kind]}

Length: at most {words} words in total. This is a firm limit, because the sheet must fit on a few printed pages.
Give each topic a fair share of that space. Write less when there is less to say.

Output format: Markdown only, no preamble, no closing remarks, no title line. Maths inline as $x^2$, or on its own
lines between $$ and $$. No pictures, no diagrams and no HTML. Write in the same language as the notes.
Use only what is in the notes. Do not add new topics.
{extra}
LECTURE: {title}

NOTES TO WORK FROM
{notes}
"""


def shorten_prompt(sheet_md: str, words: int) -> str:
    return f"""This study sheet is too long to fit on its printed pages. Make it at most {words} words in total.
Keep every "## " topic. Keep the most important facts and formulas, and drop repeats, side remarks and lesser details.
Keep the same language and the same Markdown format. Return only the shorter sheet.

SHEET TO SHORTEN
{sheet_md}
"""


def wrapup_prompt(title_hint: str, section_digest: str, depth: str, notes_language: str) -> str:
    quiz = {"quick": "five", "standard": "eight", "deep": "ten"}.get(depth, "ten")
    lang = "" if notes_language.lower() == "english" else f"Write in {notes_language}.\n"
    return f"""{ROLE}

{PLAIN_ENGLISH}

{FORMAT}

{lang}Below are the headings and opening lines of the study notes already written for a lecture.
{('The user called it: ' + title_hint) if title_hint else ''}

Write the parts that go around those notes, in exactly this order:
TITLE: <a short, clear title for the whole lecture, on the first line, plain text>
## Overview
  Five to eight bullets: what the lecture covers and why it matters.
## Concept map
  One mermaid flowchart showing how the main topics connect.
## Formula sheet
  Every key formula from the notes in one place, each with a one-line meaning. Leave this out if there are none.
## Glossary
  A table: Term | Meaning in plain words. Cover every technical term in the notes.
## Self-test quiz
  {quiz} questions that test real understanding, mixed easy to hard, each with its answer inside
  <details><summary>Show answer</summary> ... </details>.
## Where to go next
  Related topics to study next and trusted references (books, courses, official docs). Give links only when
  you are sure they exist.

NOTES SO FAR
{section_digest}
"""


def flashcards_prompt(notes_digest: str) -> str:
    return f"""From these study notes, write 20 to 40 flashcards that test the most important ideas.
Plain, simple English. One fact or idea per card.
Output only lines in the form: question<TAB>answer
No numbering, no header, no other text.

NOTES
{notes_digest}
"""


def review_prompt(notes_md: str) -> str:
    return f"""You are a careful professor checking study notes before students use them for an exam.

Check every fact, formula, symbol, proof step, worked solution, practice answer, code sample and diagram.
Fix every mistake in place. Fill any step that was skipped in a proof or worked solution.
Make sure every mermaid diagram is valid mermaid syntax.
Keep everything that is already correct exactly as it is, in the same Markdown format, including image
lines and <details> blocks. Do not add commentary about what you changed.

{PLAIN_ENGLISH}

Return only the full corrected notes.

NOTES TO CHECK
{notes_md}
"""


def ask_prompt(question: str, notes_md: str, transcript: str) -> str:
    return f"""{ROLE}

{PLAIN_ENGLISH}

Answer the student's question using the lecture notes and transcript below first. If they do not cover it,
answer from your own knowledge and say that this part was not in the lecture. Use Markdown, $...$ for maths,
and small baby steps for any calculation. Point to the part of the notes that helps, by its heading.

QUESTION
{question}

NOTES
{notes_md[:60000]}

TRANSCRIPT (may be cut)
{transcript[:40000]}
"""
