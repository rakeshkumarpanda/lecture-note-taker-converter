# Gaps and plan

This file lists what the app does not do yet, what was added to close the biggest gaps,
and what comes next.

## Added to close gaps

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
| Breaks in a class | Pause and Resume in one recording |
| Silent recordings noticed too late | A warning after 90 seconds without meeting sound, and a receipt of what the notes cover |
| A failed AI meant starting again | Try again writes only the missing parts |
| One lecture at a time | Courses with a revision guide, formula sheet and mixed test |
| Private classes | A lock that keeps everything on the computer, and a message that tells the class about the recording |
| Notes only on the computer | A phone pack that works without internet, and quiz files for Moodle, Canvas and spreadsheets |
| Webcam pictures among the slides | Areas that never stop moving are ignored, and pictures can be checked before the AI writes |

## Known limits today

1. **All computer sound is recorded, not only the meeting app.** A YouTube video or a chat ping
   playing during the call will also be heard. Your mic is still left out.
2. **Mac needs macOS 14.2 or newer** for meeting sound.
3. **The installers are not signed yet**, so Windows and Mac show a warning. The build is ready for
   it, see [SIGNING.md](SIGNING.md).
4. **Meeting speakers are not named.** Your own voice is labelled "Me" and the rest "Meeting".
   Optional speaker labels need pyannote and a free Hugging Face token.
5. **Live notes are not shown during the call.** Notes are made after you press Stop.
6. **Local AI notes are shallower** than Claude notes, and slow on computers with little memory.
7. **The Hindi and English mode is a trial.** It has not been measured on real classes.

## Next steps, in order

1. **Test on real computers and real classes**: Windows, Mac, a graphics card, Moodle and Canvas, a
   phone, and Hinglish lectures.
2. **Signed installers and the Microsoft Store**, once the accounts exist.
3. **Record only the meeting app's sound.** Small native helpers: Windows process loopback capture
   and a Core Audio process tap on Mac. The app already keeps meeting and mic in separate files, so
   only the capture part changes.
4. **Speaker names.** Speaker separation on the computer, and names read from the meeting window.
5. **Auto start from the calendar.** Offer to start recording when a class begins.
6. **Exports** to Word and Notion.
7. **Read the meeting's mute state directly** where an app allows it, to make automatic voice capture
   exact.
