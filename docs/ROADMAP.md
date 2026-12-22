# Gaps and plan

This file lists what the first version does not do yet, what was added to close the biggest gaps,
and what comes next.

## Added in this version to close gaps

| Gap found | What was added |
| --- | --- |
| AI answers and proofs can contain mistakes | A second AI pass checks every formula, proof step and answer (on by default with Claude at Deep depth) |
| Notes are read once and forgotten | Ask questions about any past lecture, with answers saved next to the notes |
| Revision needs more than reading | Self-test quiz, flashcards for Anki and Quizlet, formula sheet and glossary |
| A crash or power cut could lose a recording | Recordings are written to disk every 4 seconds, and every recording can be turned into notes later |
| Changing a setting meant listening again | Remake notes from the saved transcript and slides |
| Side talk near the user | Mic is kept apart from the meeting sound. Automatic mode keeps only what you say to the meeting |
| Unmuting twice (meeting and app) | Automatic voice capture: unmute only in the meeting. A floating bar and tray switch give manual control |
| The user's own answers in class | Notes show "My answer", honest feedback and the full answer |
| Doubts are forgotten by the end of class | Type questions while recording. The notes answer each one under its topic and say if the lecture covered it |
| Important moments get lost in long lectures | Bookmark hotkey, and marked moments get extra depth |
| No AI on the computer | Notes are still made from the transcript, slides and questions |
| Lectures in other languages | Spoken language detection and notes in any language |

## Known limits today

1. **All computer sound is recorded, not only the meeting app.** A YouTube video or a chat ping
   playing during the call will also be heard. Your mic is still left out.
2. **Mac needs macOS 14.2 or newer** for meeting sound.
3. **Python and Node.js must be installed** before setup. There is no one-click installer yet.
4. **Meeting speakers are not named.** Your own voice is labelled "Me" and the rest "Meeting".
   Optional speaker labels need pyannote and a free Hugging Face token.
5. **Live notes are not shown during the call.** Notes are made after you press Stop.
6. **Local AI notes are shallower** than Claude notes, and slow on computers with little memory.

## Next steps, in order

1. **Record only the meeting app's sound.** Small native helpers: Windows process loopback
   capture (Windows 11 and recent Windows 10) and a Core Audio process tap on Mac (macOS 14.2+).
   The app already keeps meeting and mic in separate files, so only the capture part changes.
2. **One-click installers.** Bundle Python and the engine with PyInstaller inside the Electron
   installer, sign the Mac app and the Windows installer. The CI already builds unsigned
   installers on demand.
3. **Live captions and a live outline** while recording, using Whisper in short chunks, so the
   user can see the notes take shape.
4. **Speaker names.** Built-in speaker separation without a token, and names read from the
   meeting window ("Prof. Rao is speaking").
5. **Course view.** Combine all lectures of a course into one revision guide, with a combined quiz
   and a topic map across weeks.
6. **Auto start from the calendar.** Read Google or Outlook calendar events and offer to start
   recording when a class begins.
7. **Exports.** Word and Notion export, and a phone friendly view of the notes.
8. **Read the meeting's mute state directly** where an app allows it, for example the Zoom and
   Teams desktop accessibility trees, to make automatic voice capture exact.
9. **Smarter slide capture.** Crop the slide area out of the meeting window, and read slide text
   with the AI when Tesseract is not installed.
