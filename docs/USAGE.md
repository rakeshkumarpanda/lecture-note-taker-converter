# How to use Lecture Notes Converter

## 1. Install (two minutes, no terminal)

1. Open the download page:
   https://github.com/rakeshkumarpanda/lecture-note-taker-converter/releases/latest
2. Download the file for your computer:
   - Windows: the file ending in `win-x64.exe`
   - Mac with an Apple chip (M1, M2, M3, M4): the file ending in `mac-arm64.dmg`
   - Mac with an Intel chip: the file ending in `mac-x64.dmg`
   (Not sure which Mac you have? Apple menu, About This Mac, look at "Chip".)
3. Double-click the file.
   - Windows: the app installs and opens by itself. A desktop shortcut is added.
   - Mac: drag the app into Applications, then open it from Applications.

Everything the app needs is inside it: the notes engine, speech to text, video tools and the
tools that talk to Claude, ChatGPT and Gemini. You do not need Python, Node.js or a terminal.

### The first time you open it

The app is free and not yet signed by Apple or Microsoft, so your computer asks once:

- **Windows**: if a blue "Windows protected your PC" box appears, press **More info**, then
  **Run anyway**.
- **Mac**: if the Mac says it cannot check the app, press **Done**. Open **System Settings**,
  **Privacy and Security**, scroll down and press **Open Anyway** next to Lecture Notes
  Converter. Then open the app again.

## 2. Choose the AI that writes your notes

A welcome screen opens the first time. It shows one card per AI. You can come back to it any
time in **Settings**.

| AI | What you need | What to press |
| --- | --- | --- |
| Claude | Claude Pro or Max | **Connect** |
| ChatGPT | ChatGPT Plus, Pro, Business or Edu | **Connect** |
| Gemini | A free key from Google AI Studio | **Get a free key**, sign in on the Google AI Studio page, press Create API key, paste the key on the card |
| Claude key | A key from console.anthropic.com, you pay for what you use | **Enter key** |
| Free local AI | Nothing, runs on your computer | **Set up free AI** |

There are three ways: a plan you pay for, a key, or a free AI on your own computer. Each card says
what the notes are like, what it costs and where your lecture goes. With a free Gemini key, Google
may use what you send to improve its products, so do not use it for private classes.

Gemini works with a key only. Google does not allow other programs to use the sign-in of a Google
plan, and can close the account of people who do.

Not sure yet? Press **See sample notes** on the welcome screen to read a finished set of notes
before you connect anything.

Pressing **Connect** downloads that AI's helper into the app (a minute or two), then opens your
browser. If the Claude page shows an **Authentication code** after you press Authorize, press
**Copy code**, paste it into the box that appears on the Claude card, and press **Finish sign in**.
A sign-in that is not finished in 5 minutes stops by itself, and **Cancel** stops it at once. Sign in with the account you already pay for and come back to the app. The app then sends
one short test question. The card turns green and says **Ready**.

The app keeps its own sign-in, apart from any Claude Code, Codex or Gemini you set up yourself, so
settings made elsewhere cannot break your notes. Press **Test connection** on a card at any time.
A green dot means the AI answered. A red dot means it did not, and the message says why in plain
words. The chosen AI is checked again by itself when you open Settings, if its last check is more
than 10 minutes old.

Each card also has **Model** and **Effort**. Leave both on **Default** if unsure.

- **Model**: which version of that AI writes the notes. A bigger model gives deeper notes but
  uses more of your plan. ChatGPT and free local AI show the models your account or computer
  really has. Pick **Other** to type any model name.
- **Effort**: how long the AI thinks before it writes. Higher effort helps with proofs and
  hard maths, but is slower and uses more of your plan. Free local AI shows **Thinking** on or
  off instead. Gemini has no effort setting.

The choice is saved at once and used for the next notes, including **Remake**.

**Use this** picks which AI writes your notes. **Automatic** uses the first ready one in this
order: Claude, ChatGPT, Gemini, free local AI, API key. If one fails or runs out of use in the
middle, the app moves to the next one by itself. If none is ready, the app still makes basic
notes from the transcript, slides and class questions.

**Free local AI**: the first press opens the Ollama download page. Install Ollama, open it, then
press **Set up free AI** again. The app downloads a model of about 5 GB. A computer with 16 GB of
memory gives good results.

Notes made with a subscription cost nothing extra, but a long lecture uses a fair share of that
plan's usage limit for the day.

## 3. Start the app

A short guided tour opens the first time, right after the welcome screen. It shows each part of
the app in 8 steps. Open it again any time with **Take the tour** at the top of the window.


Double-click **Lecture Notes Converter** on your desktop (Windows) or in Applications (Mac).

The badge at the top right shows which AI will write the notes. Open **Settings** and press
**Check setup** to see every part.

### Mac only: allow recording the first time

macOS asks for permission the first time. Allow all three in System Settings, Privacy and Security:

- **Screen Recording** (for slides)
- **System Audio Recording** (for the meeting sound, needs macOS 14.2 or newer)
- **Microphone** (only used when you switch your mic on)

After you allow Screen Recording, quit the app and open it again.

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
   **Copy a message for the meeting chat** gives you a ready message that tells the class about the
   recording. It says truthfully where the lecture goes with the AI you chose.
7. Press **Start recording**. You can minimise the window. Recording continues in the background.
8. A small bar floats at the top of your screen while you record. It shows the time, a
   **My voice** switch, **Ask**, **Mark**, **Pause** and **Stop**. It stays above Zoom, Teams and Meet, and it is
   left out of the screen recording so it never covers a slide.
   - Flip **My voice** on to keep everything you say for a while, in any mode.
   - The same switch is in the app window, in the tray menu, and on **Ctrl+Shift+M**
     (Mac: **Cmd+Shift+M**).
9. Press **Mark** or **Ctrl+Shift+B** (Mac: **Cmd+Shift+B**) at any moment that matters, for
   example an exam hint. These moments get extra depth in the notes.
   Have a doubt? Press **Ask** or **Ctrl+Shift+D** (Mac: **Cmd+Shift+D**), type it and press
   Enter. See "Ask your doubts while you listen" below.
   Taking a break? Press **Pause** on the floating bar, in the app window or in the tray menu, and
   **Resume** when the class continues. Nothing is recorded in between, the clock stops, and the
   whole lecture stays in one recording and one set of notes.
   If no meeting sound comes in for 90 seconds, the bar and the window tell you, so you can fix it
   while the class is still on.
10. When the call ends, press **Stop and make notes now**, or **Stop, make notes later** if
    another session starts right away. You can start the next recording at once either way.

### Ask your doubts while you listen

Type a question the moment you have it, so you do not forget it. Use **Ask** on the floating bar,
**Ctrl+Shift+D** (Mac: **Cmd+Shift+D**), or the **Your questions** box in the app window. Add as many
as you like. In the app window you can reword or remove them until you press Stop. Each question
is saved at once with the time you started typing it. Nobody in the call sees it.

When the notes are made, the AI answers every question. It uses the time, the slide on screen and
what the teacher said, even if the teacher explained it later. In the PDF:

- **Your questions**, near the top, lists them all with a link to each answer.
- Each answer sits under the topic it belongs to, in **Your questions answered**.
- A line on each answer says whether the lecture covered it. When it did not, the answer comes
  from the AI's own knowledge, so check it with your teacher or a textbook.

**Remake** answers the questions again. If no AI is available, the notes keep your questions with
what was said at that time.

### Back-to-back sessions

Recording never waits for notes. While notes for one session are being made, you can start the
next recording. Press **Keep using the app** to hide the progress window. A small label at the top
shows how far the notes are and how many jobs are waiting. Notes jobs run one after another by
themselves, at a lower priority so the recording keeps all the power it needs.

Recordings you saved for later show **no notes yet** in **My notes**, under **Recordings**. Press
**Make notes** on any of them whenever you like. **Remove** moves notes or a recording to the
Trash (Recycle Bin on Windows), so you can still bring it back.
11. Wait while the app turns speech into text, finds slides and writes the notes. A one hour
    lecture usually takes 10 to 30 minutes, depending on your computer and the AI.
12. Read the receipt. It shows how much was recorded, how much the notes cover, and any part that
    failed.
13. Press **Download PDF**.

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

You can also press **Open notes** to read them in a window of the app, where solutions can be folded.
Topics, slides and class questions have a **Hear this** button that plays that moment of the
recording. **Open in browser** at the top opens the same notes in your browser.

If making notes stops part way, press **Try again**. The parts that were finished are kept, so the
AI writes only the missing ones.

### Check the slide pictures first

Tick **Let me check the slide pictures before the AI writes** on the Record or From files screen.
The app then shows the pictures it found. Untick the ones that should not be in the notes and press
**Write the notes**. If you are away, it goes on by itself after 10 minutes.

A webcam or another area that never stops moving is ignored, so it does not fill the notes with
pictures of a face.

## 4b. Make notes from a video playing on your computer

Use this for a recorded session you can only watch, not download: a course player, a Teams or
Zoom recording, a video in a browser or a file in your own media player.

1. Open **Record** and choose **A video playing on my computer**.
2. Pick the screen or the player window, and tick the box.
3. Press **Start recording, then press play**, then play the video.
   Keep it visible on screen so slides are caught. You can turn the volume down. The app still
   hears the sound.
4. When the video ends, press **Stop and make notes now** (or **Stop, make notes later**).

Your mic is never used in this mode.

Board lectures: when the trainer writes or draws on a board (real or digital), the app saves the
board when it is fullest, just before it is wiped or scrolled. It removes the trainer from the
picture where it can, by combining several moments. The AI then copies the board into clean form:
diagrams as drawings, code as code and formulas as maths. Claude, ChatGPT and Gemini read board
pictures well. Free local AI mostly cannot. You can turn this off in Settings with "Catch writing
on a board". Tip: playing at 1.25x speed is fine. Faster than 1.5x makes
speech to text less accurate.

## 5. Make notes from files

1. Open **From files**.
2. Drop in everything from the same lecture: the recording, the slides, a transcript and any
   handouts. Supported: MP4, MOV, MKV, WEBM, MP3, WAV, M4A, PDF, PPTX, DOCX, TXT, MD, SRT, VTT,
   PNG and JPG.
3. Or paste a video link: YouTube, Vimeo, a course site and about 1,800 other sites work. If the
   video has captions, the app uses them, which is faster and usually more accurate. Chapters
   become marked moments, and the description (with its links) feeds the reading list.
   Private or paid videos that need a sign in cannot be downloaded. For those, use step 4b.
   If YouTube is busy ("Too Many Requests") the app waits and tries again. If it still cannot
   download, it plays the video in a hidden window in the background and records it, so notes
   are still made. This takes as long as the video.
4. Press **Make notes**, then **Download PDF**.

Tip: name a transcript file with the word "transcript" in it, so it is read as speech and not as
a handout.

## 6. Use your notes later

Open **My notes** to:

- **Download PDF** again
- **Summary**: a separate PDF of the whole lecture, 5 pages at most
- **Cheatsheet**: a separate PDF with the formulas, definitions, steps and common mistakes, 3 pages at most
- **Phone pack**: one file with the notes, the flashcards and the quiz. Send it to your phone and
  open it in the browser there. It works without internet
- **Download flashcards** for Anki or Quizlet
- **Quiz file** for Moodle, Canvas or a spreadsheet. Check the questions first, because the AI wrote them
- **Subtitles**: caption files (SRT and VTT) with the times of the recording
- **Ask** a question about the lecture. The answer uses the notes and transcript first, and is
  saved in `questions_and_answers.md`
- **Make slides**, then **Open slides** or **Download slides** (see 6b)
- Download the **Markdown** file to edit the notes
- **Remake** the notes with new settings, for example a different depth or language, without
  listening to the recording again. Slide times, marked moments and the title are kept
- Search all your notes by any word

The summary and the cheatsheet are written by your AI the first time you press the button, which can
take a few minutes. After that they open at once. They are extra files, so your full notes stay as
they are. After a **Remake** they are written again from the new notes. Without an AI they are put
together from the section summaries already in the notes.

Every topic in the full notes ends with a green **Section summary** box for quick revision. Notes
made with an older version of the app get these boxes when you press **Remake**.

Every recording is listed under **Recordings**, even if the app closed early. Press **Make notes**
to try again at any time.

### Courses

Put the lectures of one subject together. In **My notes**, press **New course**, give it a name and
tick its lectures. The app makes one revision guide, one formula sheet without repeats and one mixed
test with up to 40 questions. Every item says which lecture it comes from. Lectures without notes are
named, so you know what is missing. Make it again after you add a lecture.

## 6b. Teaching slides with animations

The app can turn any lecture into a PowerPoint file, whatever it came from: a live class, a video
playing on your computer, a YouTube link or files. The slides are made from the finished notes, so
this also works for lectures you recorded earlier.

- **With new notes:** tick "Also make teaching slides" on the Record or From files screen. The app
  remembers your choice.
- **For notes you already have:** open **My notes** and press **Make slides**.

What is in the slides:

- Each click shows the next step: diagrams grow box by box, formulas explain one symbol at a time,
  worked problems open one step at a time, and code marks the lines being explained
- Lecture pictures, comparison tables, questions asked in class, a recap and a word list
- Under every slide, the speaker notes hold the full explanation, an example, a common mistake and a
  question to ask the class. A teacher can read from them, and a student can learn from them alone

Press F5 in PowerPoint to start. To read the explanations while studying, choose View, Notes Page.
You can change any text, colour or box. The file also opens in Keynote, Google Slides and the free
LibreOffice, where some animations can look a little different.

Making slides uses more of your AI plan. Without an AI, the app still makes basic slides
from the main points. **Make slides again** keeps your last file as `slides_previous.pptx`.

## 7. Private classes

Turn on **Only on this computer** in **Settings**. Then no AI on the internet is used, also not when
the free local AI fails. The app checks this again before every request. You need the free local AI
for good notes. Without it you get basic notes. Video links and the speech model are still
downloaded from the internet.

## 8. Classes in Hindi and English mixed (trial)

In **Settings**, set **Language spoken in class** to **Hindi + English mixed class (trial)**. The app then
uses a speech model made for Hinglish, which writes Hindi words in English letters. It downloads
once. If it cannot be loaded, the usual model is used and the app tells you.

This is a trial. It has not been tried on real classes yet, so compare the first notes with the
recording.

## Settings

| Setting | What it does |
| --- | --- |
| Only on this computer | Blocks every AI on the internet (step 7) |
| Which AI writes the notes | Automatic order, or force one AI. Model and effort are on each AI card |
| How deep | Deep (default), Standard or Quick |
| Write the notes in | Any language, for example Hindi or Spanish |
| Language spoken in class | Leave on Find out by itself, or pick the language for better accuracy |
| Speech model | Automatic picks one for your computer, and a larger one if you have an NVIDIA graphics card. Larger is more accurate and slower |
| Claude API key, Gemini API key | Optional, stored encrypted on your computer |
| Extra instructions | Added to every note, for example "add exam tips for GATE" |
| Save notes in | Where recordings and notes are kept |

## Where files are kept

By default in `Documents/LectureNotes`:

- `recordings/<date>_<name>/` holds `screen.webm`, `meeting.webm`, `mic.webm` and `session.json`
- `notes/<date>_<name>/` holds `notes.pdf`, `notes.html`, `notes.md`, `flashcards.txt`,
  `transcript.txt`, subtitles and the slide pictures
- `courses/<name>/` holds the revision guide, formula sheet and mixed test of a course

## Common problems

| Problem | Fix |
| --- | --- |
| Badge says "No AI found" | Open Settings and press Sign in on one AI card (step 2) |
| Sign in window did not open | Press Sign in again. The app opens the sign in page in your browser |
| Gemini is not ready | Press Get a free key, make one on the Google AI Studio page and paste it on the card. A Google sign-in without a key no longer works |
| Mac: "Could not list screens" although the switch is on | Press Fix and restart on the Record tab, then press Allow when the Mac asks. Each new version needs this once, because the app is not signed by Apple. By hand: in Screen & System Audio Recording, select Lecture Notes Converter, press the minus button, then reopen the app |
| A video link fails | The app retries a busy site, then uses captions, then the speech, then plays the video in a hidden window. If all of that fails, the site needs a sign in. Play it on your computer instead (step 4b) |
| Making notes stopped part way | Press Try again on the progress screen. Your inputs and the finished parts are kept |
| No meeting sound on Mac | Allow System Audio Recording, and use macOS 14.2 or newer |
| Speech model download fails | The first run needs internet once to download the speech model |
| Slides are missing | Record the whole screen, and keep the slides visible on screen |
| Notes are too short with local AI | Use a larger model, or sign in to Claude, ChatGPT or Gemini |

## For developers: run from source

You need Python 3.10+, Node.js 22 and Git.

```bash
git clone https://github.com/rakeshkumarpanda/lecture-note-taker-converter
cd lecture-note-taker-converter
bash scripts/setup.sh            # Mac or Linux
# Windows: powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
cd app && npm start
```

To publish new installers, raise the version in `app/package.json` and push to main. GitHub
builds the Windows and both Mac installers and publishes them on the Releases page.
[SIGNING.md](SIGNING.md) says how to make them trusted by Windows and Mac.

## Build the installer on your own computer

You only need this if GitHub cannot build it for you.

1. Install Python 3.12 from https://www.python.org/downloads/ (on Windows, tick "Add python.exe to PATH").
2. Install Node.js 22 LTS from https://nodejs.org
3. Download this project (green Code button, Download ZIP) and unzip it.
4. Windows: double-click `scripts\build-installer.bat`. Mac: double-click `scripts/build-installer.command`
   (if the Mac blocks it, right-click it and choose Open).
5. Wait 10 to 20 minutes. The installer appears in the `app/dist` folder.

Each computer builds only its own kind: a Windows PC makes the Windows installer, a Mac makes the
installer for its own chip.
