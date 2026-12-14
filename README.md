# Lecture Notes Converter

Record any class or meeting, or drop in any lecture file, and get deep study notes as a PDF.
The notes are written in plain, simple English.

It works with Teams, Zoom, Google Meet, Webex and any other app, because it records your screen
and your computer's sound. Nothing joins your call as a bot. Your own voice is kept apart from the meeting: in automatic mode
you just unmute in the meeting to ask or answer, and side talk near you is dropped. A floating
switch lets you control it by hand too.

## What the notes contain

- Key ideas for each topic, with the spoken details merged into the slide points
- Slide pictures placed next to the text they belong to
- Formulas with every symbol explained, and full proofs where needed
- Diagrams and decision trees
- Code samples
- Every question asked in class: what the student asked, what the teacher said, and a fuller answer
- Every worked problem solved again in small steps
- New practice problems with full solutions
- Side terms and related topics the lecture skipped
- Overview, concept map, formula sheet, glossary and a self-test quiz
- Trusted links for further study
- Flashcards you can import into Anki or Quizlet

## Which AI writes the notes

1. **Claude, through Claude Code**, if it is installed and signed in with your Claude subscription.
   This costs nothing beyond your plan and gives the best notes.
2. **Free local AI through Ollama**, if Claude is not available.
3. **A Claude API key**, if you add one in Settings.

If none of these is available, the app still makes notes from the transcript, slides and class
questions, and tells you how to get full notes.

Speech to text always runs on your own computer with Whisper, for free.

## Get started

See the step by step guide: [docs/USAGE.md](docs/USAGE.md).

Short version:

```bash
git clone https://github.com/rakeshkumarpanda/lecture-note-taker-converter
cd lecture-note-taker-converter
bash scripts/setup.sh            # Mac
# or on Windows (PowerShell):  powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
cd app && npm start
```

## Project layout

| Folder | What it holds |
| --- | --- |
| `app/` | The desktop app (Electron): recorder, file drop, progress, library, settings, PDF printing |
| `engine/` | The notes engine (Python): reads files, speech to text, slide finder, Q and A finder, AI, HTML |
| `scripts/` | One-time setup scripts for Mac and Windows |
| `docs/` | How to use the app, and the plan for what comes next |

The engine also works on its own from the command line:

```bash
.venv/bin/lecturenotes process lecture.mp4 slides.pdf -o my_notes
.venv/bin/lecturenotes ask my_notes "Why does the proof need the right angle?"
.venv/bin/lecturenotes doctor
```

## Tests

```bash
cd engine && ../.venv/bin/pytest            # engine tests
cd app && npm test                          # app tests
```

GitHub Actions runs the engine tests on Windows, Mac and Linux, a real speech to text test, and a
full run of the app that records, stops, makes notes and prints a PDF.

## Privacy

Recordings, transcripts and notes stay on your computer. Only the text and slide pictures of the
lecture are sent to the AI you choose (Claude), and nothing is sent anywhere when you use the free
local AI. Many places require everyone on a call to agree before it is recorded. The app asks you to
confirm this before each recording.
