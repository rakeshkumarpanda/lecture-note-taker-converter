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

HINGLISH_NOTE = (
    "The class was taught in a mix of Hindi and English. Hindi words in the transcript are written in English letters, "
    "and the computer may have misheard some. Work out the meaning from the subject and the slides. Write the notes only "
    "in the language asked for, and keep technical terms in English."
)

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


def wrapup_prompt(title_hint: str, notes: str, notes_language: str) -> str:
    lang = "" if notes_language.lower() == "english" else f"Write in {notes_language}.\n"
    return f"""{ROLE}

{PLAIN_ENGLISH}

{FORMAT}

{lang}Below are the study notes already written for a lecture. Long parts may be cut.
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
## Where to go next
  Related topics to study next and trusted references (books, courses, official docs). Give links only when
  you are sure they exist.

NOTES SO FAR
{notes}
"""


def study_prompt(notes: str, cards: int, quiz: int) -> str:
    return f"""From the study notes below, write about {cards} flashcards and {quiz} quiz questions.

{PLAIN_ENGLISH}

Rules:
- Cover every topic in the notes, not only the first ones. Test the ideas, formulas and steps that matter most.
- Use only facts that are in the notes. Each card and question must make sense on its own.
- Do not name any person from the class, and do not write about who asked what.
- A flashcard holds one fact or idea.
- A quiz question has four choices and exactly one right answer. The wrong choices are mistakes a student could
  really make. Mix easy and hard, and do not always put the right answer in the same place.
- Work out every answer again before you write it down.
- Maths inline as $x^2$. No pictures, tables or headings.
- Write in the same language as the notes. Keep the capital words and the === lines in English, exactly as shown.

Output only entries in this format:
=== CARD
TOPIC: <the "## " heading it belongs to, copied word for word>
Q: <question>
A: <answer>

=== QUIZ
TOPIC: <the "## " heading it belongs to, copied word for word>
Q: <question>
A: <choice>
B: <choice>
C: <choice>
D: <choice>
ANSWER: <the letter of the right choice>
WHY: <one or two sentences on why it is right>

NOTES TO TEST
{notes}
"""


def course_prompt(name: str, summaries: str, notes_language: str, custom: str) -> str:
    lang = "" if notes_language.lower() == "english" else f"Write in {notes_language}.\n"
    extra = f"\nExtra instructions from the user:\n{custom.strip()}\n" if custom.strip() else ""
    return f"""{ROLE}

{PLAIN_ENGLISH}

{lang}Below are the section summaries of every lecture in one course. Write the opening of a revision guide for the
whole course. The summaries themselves are printed after your text, so do not repeat them one by one. Show how the
lectures fit together.

Write these parts, in this order:
## How the course fits together
  Four to eight bullets on how the ideas build on each other from lecture to lecture.
## The big ideas
  One "### " heading for each main idea of the course, five to ten in all. Under it, three to five short bullets with
  what a student must know, joining what different lectures said about it.
## Easy to mix up
  A table: These two | How to tell them apart | Lectures. Only ideas from this course.
## What to revise first
  A numbered list, most important first, with one reason each.

Rules:
- End every bullet, table row and list item with the lectures it comes from, exactly like (Lecture 2) or
  (Lectures 2 and 5). Use only the lecture numbers given below.
- Use only facts that are in the summaries.
- At most 1500 words. Markdown only, no preamble, no pictures, no diagrams, no HTML. Maths inline as $x^2$.
{extra}
COURSE: {name}

LECTURES IN THE COURSE
{summaries}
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


# ---------------------------------------------------------------- teaching slides
SLIDE_FORMAT = """Answer only with slides in this exact plain format. Each slide starts with a line "=== kind". After it comes one
"name: value" per line. Parts inside a line are separated by " :: ". No other text before, between or after the slides.

=== section
title: The topic, in a few words
text: One or two sentences on what this topic is and why it matters

=== concept
title: The one message of this slide, as a short statement
point: Short name (1 to 5 words) :: One or two full sentences that explain it
point: Short name :: One or two full sentences
image: assets/slide_003.png
remember: The one line to take away

=== diagram
title: How the parts connect
node: a :: Name of the box :: What happens here, in at most 12 words
node: b :: Is the value found? :: At most 12 words
edge: a -> b :: short label, or leave the label out

=== formula
title: What the formula says
math: c^2 = a^2 + b^2
text: What it means in words
symbol: $c$ :: what it stands for, with its unit if it has one

=== steps
title: Worked example, proof or method
problem: The full problem, with all the numbers
step: What we do and why, in one sentence :: 3^2 + 4^2 = 25
step: A step that needs no formula
final: The answer

=== code
title: What the code does
```python
def f(x):
    return x + 1
```
explain: 1 :: What line 1 does and why
explain: 2-3 :: What lines 2 to 3 do and why

=== compare
title: How they differ
columns: Feature :: First thing :: Second thing
row: Speed :: Fast :: Slow

=== question
title: Asked in class
question: The question
answer: The full answer, in two to five sentences

EVERY kind except "section" also takes these lines, which go into the speaker notes under the slide:
say: The full explanation, 80 to 180 words, as a good teacher would say it aloud while clicking through the slide, in the
  same order as the slide. It must be complete enough for a student who missed the class to understand the slide alone.
example: A concrete everyday or numeric example, different from the one on the slide
mistake: A mistake students often make here, and how to avoid it
ask: A quick question to ask the class :: its answer"""

SLIDE_RULES = """How to build good teaching slides:
- One idea on each slide. Go from simple to hard. Never use an idea before a slide has explained it.
- Each point, box, step, symbol, row and explanation appears on its own click, in the order you write it. Write them in
  the order a teacher explains them.
- Pick the kind that shows the idea best. Use "diagram" for any process, flow, cause, hierarchy or decision (3 to 8 boxes,
  end a decision box with a question mark). Use "steps" for every worked problem, proof and derivation. Use "formula" for
  each key formula, with every symbol explained. Use "compare" when two to four things are set side by side.
- A "concept" slide has 2 to 5 points. Do not put many concept slides in a row when another kind fits.
- Keep what is on the slide short. The long explanation goes in "say".
- Use a lecture picture ("image:") only when it shows something words cannot: a drawing, a graph, a board, a screen. Use
  only paths that appear in the notes, each at most once. Do not use pictures of the speaker or of plain text.
- Turn questions that were asked in class into "question" slides titled "Asked in class".
- Turn each question under "Your questions answered" into a "question" slide titled "A question to clear up". When the
  notes say its answer is not covered, or only partly covered, in the lecture, say so at the start of "say".
- Keep every fact, number, formula and result exactly as in the notes. Do not add facts you are not sure of.
- Maths on a "math:" line, or after " :: " on a "step:" line, is LaTeX without dollar signs, one equation on a line, no
  aligned blocks. Maths inside a sentence goes between single dollar signs and stays short, such as $x^2$.
- Code has at most 18 lines on a slide. Cut longer code into parts. Count the lines from 1 on each slide."""


def _slide_language(notes_language: str) -> str:
    if not notes_language or notes_language.lower() == "english":
        return ""
    return (f"Write every value in {notes_language}, keeping the same plain style. Keep the slide kinds and the names before "
            "the colon in English.\n")


def slides_prompt(notes_part: str, number: int, total: int, title: str, depth: str, notes_language: str, custom: str) -> str:
    amount = {"quick": "2 to 4", "standard": "4 to 7"}.get(depth, "6 to 12")
    extra = f"Extra instructions from the user:\n{custom.strip()}\n" if custom.strip() else ""
    return f"""You are an excellent professor making slides to teach from. A professor will explain each slide click by click, and
a student will also study the same slides alone.

{PLAIN_ENGLISH}

{SLIDE_FORMAT}

{SLIDE_RULES}

{_slide_language(notes_language)}{extra}Below are the finished study notes for part {number} of {total} of the lecture '{title}'. Start each main topic ("## " heading)
with one "section" slide, then write {amount} slides for it. Cover every key idea, formula, worked problem, code sample and class
question in the notes. From the practice problems, use one per topic as a "steps" slide.

NOTES
{notes_part}

Now write the slides for this part."""


def slides_ends_prompt(title: str, topics: str, around: dict[str, str], notes_language: str) -> str:
    extra = "\n\n".join(f"{k.upper()}\n{v[:6000]}" for k, v in around.items() if k in ("overview", "self-test quiz", "formula sheet"))
    return f"""You are an excellent professor making slides to teach from. The slides for each topic of the lecture '{title}' are
done. Write the opening and the closing.

{PLAIN_ENGLISH}

{SLIDE_FORMAT}

{SLIDE_RULES}

{_slide_language(notes_language)}Write exactly these, in this order:
1. A "concept" slide with what students will be able to do after this lecture (3 to 5 points).
2. A "concept" slide with what they need to know first, each point with a one-sentence reminder.
3. A "diagram" slide that shows how the topics connect.
4. A "section" slide for the recap.
5. A "concept" slide with the most important ideas of the lecture.
6. Three to five "question" slides that check real understanding, from easy to hard, titled "Check yourself".

TOPICS OF THE LECTURE
{topics}

{extra}

Now write the slides."""
