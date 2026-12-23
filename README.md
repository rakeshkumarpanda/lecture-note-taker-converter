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
- Your own doubts, typed while you listen, each answered under the topic it belongs to
- Every worked problem solved again in small steps
- New practice problems with full solutions
- Side terms and related topics the lecture skipped
- Overview, concept map, formula sheet, glossary and a self-test quiz
- Trusted links for further study
- Flashcards you can import into Anki or Quizlet
- Teaching slides (PowerPoint) with click by click animations and a full explanation in the speaker notes
- A short summary at the end of every section, in a green box, for quick revision

Two more PDFs can be made from any finished notes: a **summary** of the whole lecture (5 pages at
most) and a **cheatsheet** (3 pages at most). You also get subtitles, a phone pack that works without internet, a
quiz file for Moodle, Canvas or a spreadsheet, and a course view that joins many lectures into one
revision guide, formula sheet and mixed test. Topics in the notes can play their moment of the
recording.

## Which AI writes the notes

Pick one on the app's screen and sign in with the account you already have. No terminal.

1. **Claude** with your Claude Pro or Max plan
2. **ChatGPT** with your ChatGPT plan
3. **Gemini** with a free key from Google AI Studio
4. **Free local AI** through Ollama, on your own computer
5. **An API key** (Claude), if you prefer to pay per use

In Automatic mode the app uses the first one that is ready and moves to the next if one fails.
If none is available, it still makes notes from the transcript, slides and class questions.

Speech to text always runs on your own computer with Whisper, for free.

## What you can make notes from

- A live class or meeting on Teams, Zoom, Meet, Webex or any other app
- A video playing on your computer, such as a recorded session or course player
- A video link: YouTube and about 1,800 other sites (uses the video's own captions when it has them)
- Files: audio, video, PDF, PowerPoint, Word, text, subtitles, transcripts and pictures

## Get started

1. Download the installer for your computer from the
   [Releases page](https://github.com/rakeshkumarpanda/lecture-note-taker-converter/releases/latest).
2. Double-click it.
3. Pick your AI on the welcome screen and press Sign in.

Full guide: [docs/USAGE.md](docs/USAGE.md). Every feature: [docs/FEATURES.md](docs/FEATURES.md). Trusted installers: [docs/SIGNING.md](docs/SIGNING.md).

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
.venv/bin/lecturenotes slides my_notes      # animated PowerPoint slides
.venv/bin/lecturenotes ask my_notes "Why does the proof need the right angle?"
.venv/bin/lecturenotes sheet my_notes summary       # or cheatsheet
.venv/bin/lecturenotes quiz my_notes --format gift   # or csv, qti
.venv/bin/lecturenotes course notes_1 notes_2 -o my_course --name "Algebra"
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
lecture are sent to the AI you choose. Turn on **Only on this computer** in Settings and no AI on the
internet is used at all. Many places require everyone on a call to agree before it is recorded. The app asks you to
confirm this before each recording.
