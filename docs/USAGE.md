# How to use Lecture Notes Converter

## 1. One-time setup (about 10 minutes)

You need:

- Python 3.10 or newer: https://www.python.org/downloads/
  On Windows, tick "Add python.exe to PATH" during install.
- Node.js LTS: https://nodejs.org
- Git: https://git-scm.com/downloads

Then open a terminal (Mac: Terminal, Windows: PowerShell) and run:

```bash
git clone https://github.com/rakeshkumarpanda/lecture-note-taker-converter
cd lecture-note-taker-converter
```

Mac:

```bash
bash scripts/setup.sh
```

Windows:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

The script installs the notes engine, downloads the speech model once, installs the app and
prints what is ready.

## 2. Choose the AI that writes your notes

Pick one. You can do both, and the app will use Claude first.

**Your Claude subscription (best notes, no extra cost)**

```bash
npm install -g @anthropic-ai/claude-code
claude auth login
```

Sign in with the same account as your Claude subscription. A long lecture uses a good share of a
Pro plan's usage for that session.

**Free local AI (no account needed)**

1. Install Ollama from https://ollama.com
2. Run `ollama pull qwen3:8b` (needs about 16 GB of memory for good results)

## 3. Start the app

```bash
cd app
npm start
```

The badge at the top right shows which AI will write the notes. Open **Settings** and press
**Check setup** to see every part.

### Mac only: allow recording the first time

macOS asks for permission the first time. Allow all three in System Settings, Privacy and Security:

- **Screen Recording** (for slides)
- **System Audio Recording** (for the meeting sound, needs macOS 14.2 or newer)
- **Microphone** (only used when you switch your mic on)

If you run the app from Terminal, macOS lists **Terminal** instead of the app. Allow Terminal, then
quit and start the app again.

## 4. Record a live class or meeting

1. Join your Teams, Zoom or Meet call as usual.
2. In the app, open **Record**.
3. Type a name, for example "Data Structures week 5".
4. Choose what to record. **Whole screen** is the safest choice, because slides are caught even
   if the meeting window moves.
5. Choose how your own voice is captured:
   - **Automatic** (default, recommended): just unmute in your meeting as usual when you ask or
     answer. You do not need to touch the app. The app keeps what you say to the meeting and drops
     side talk. See "How automatic voice capture works" below.
   - **Only when I switch my voice on in this app**: turn on the **Capture my voice** switch
     before you speak and off after.
   - **Always include my mic**, or **Never use my mic**.
6. Tick the box that confirms everyone knows the call is recorded.
7. Press **Start recording**. You can minimise the window. Recording continues in the background.
8. A small bar floats at the top of your screen while you record. It shows the time, a
   **My voice** switch, **Mark** and **Stop**. It stays above Zoom, Teams and Meet, and it is
   left out of the screen recording so it never covers a slide.
   - Flip **My voice** on to keep everything you say for a while, in any mode.
   - The same switch is in the app window, in the tray menu, and on **Ctrl+Shift+M**
     (Mac: **Cmd+Shift+M**).
9. Press **Mark** or **Ctrl+Shift+B** (Mac: **Cmd+Shift+B**) at any moment that matters, for
   example an exam hint. These moments get extra depth in the notes.
10. When the call ends, press **Stop and make notes**.
11. Wait while the app turns speech into text, finds slides and writes the notes. A one hour
    lecture usually takes 10 to 30 minutes, depending on your computer and the AI.
12. Press **Download PDF**.

In the notes, your questions appear as **I asked / Teacher said / Fuller answer**. When you
answered a question, the notes show **My answer**, **Was my answer right?** with honest, kind
feedback, the **Full answer**, and one follow-up practice question.

### How automatic voice capture works

Zoom, Teams and Meet do not let other apps read their mute button, so the app cannot see the
moment you unmute. Instead it records your mic separately and, after the call, looks at what
happened around each thing you said:

- When you unmute to ask or answer, the others go quiet and listen. So the meeting sound is
  mostly silent while you talk.
- The conversation continues around you: the teacher asked just before, you asked a question, or
  someone replied right after you.

Speech that meets these tests is kept. Speech that happened while the teacher kept talking, or
that nobody in the meeting reacted to, is treated as side talk and dropped. The progress list
shows each decision, for example "kept 31s: asked a question".

It can get it wrong in two cases. If you ask something and nobody replies, it may be dropped. If
you chat with someone in the room during a long pause and the teacher speaks right after, it may
be kept. Use the **My voice** switch when you want to be sure.

Your mic recording stays on your computer in the recording folder.

You can also press **Open notes** to read them in your browser, where solutions can be folded,
and **Download flashcards** to import them into Anki or Quizlet.

## 5. Make notes from files

1. Open **From files**.
2. Drop in everything from the same lecture: the recording, the slides, a transcript and any
   handouts. Supported: MP4, MOV, MKV, WEBM, MP3, WAV, M4A, PDF, PPTX, DOCX, TXT, MD, SRT, VTT,
   PNG and JPG. You can also paste a YouTube link if yt-dlp is installed (`pip install yt-dlp`).
3. Press **Make notes**, then **Download PDF**.

Tip: name a transcript file with the word "transcript" in it, so it is read as speech and not as
a handout.

## 6. Use your notes later

Open **My notes** to:

- **Download PDF** again
- **Ask** a question about the lecture. The answer uses the notes and transcript first, and is
  saved in `questions_and_answers.md`
- Download the **Markdown** file to edit the notes
- **Remake** the notes with new settings, for example a different depth or language, without
  listening to the recording again
- Search all your notes by any word

Every recording is listed under **Recordings**, even if the app closed early. Press **Make notes**
to try again at any time.

## Settings

| Setting | What it does |
| --- | --- |
| Which AI writes the notes | Automatic order, or force one AI |
| How deep | Deep (default), Standard or Quick |
| Write the notes in | Any language, for example Hindi or Spanish |
| Spoken language | Leave empty to detect it, or set it (en, hi, es) for better accuracy |
| Speech model | Larger is more accurate and slower |
| Local AI model | Which Ollama model to use |
| Claude API key | Optional, stored encrypted on your computer |
| Extra instructions | Added to every note, for example "add exam tips for GATE" |
| Save notes in | Where recordings and notes are kept |

## Where files are kept

By default in `Documents/LectureNotes`:

- `recordings/<date>_<name>/` holds `screen.webm`, `meeting.webm`, `mic.webm` and `session.json`
- `notes/<date>_<name>/` holds `notes.pdf`, `notes.html`, `notes.md`, `flashcards.txt`,
  `transcript.txt` and the slide pictures

## Common problems

| Problem | Fix |
| --- | --- |
| Badge says "Setup needed" | Run the setup script again, or set the Python path in Settings |
| Badge says "No AI found" | Sign in to Claude Code or start Ollama (step 2) |
| No meeting sound on Mac | Allow System Audio Recording, and use macOS 14.2 or newer |
| Speech model download fails | The first run needs internet once to download the speech model |
| Slides are missing | Record the whole screen, and keep the slides visible on screen |
| Notes are too short with local AI | Use a larger model, or sign in to Claude Code |
