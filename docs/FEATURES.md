# Everything your app can do

Lecture Notes Converter, version 0.6.0. Updated 23 December 2026.

This list covers every feature in this version. It is updated after every build. Lines that start with "New" were added in version 0.6.0. Section 10 says what has not been tried on real computers yet.

## 1. Record a live class or meeting

- Records your screen and your computer's sound in Teams, Zoom, Google Meet, Webex or any other app
- No bot joins the call
- Captures your own voice automatically when you unmute in the meeting, and drops side talk near you
- Four voice choices: automatic, only when you switch it on, always, or never
- A small floating bar shows the time, a voice switch, Ask, Mark, Pause and Stop. It does not appear in the recording
- New: Pause for a break and Resume after it. The whole class stays in one recording
- New: A warning when no meeting sound comes in for 90 seconds
- Mark an important moment, such as an exam hint, to get extra depth in the notes
- Type your doubts during the class, and reword or remove them before you stop
- Saves to disk every few seconds, so a crash does not lose the whole recording
- Record sessions back to back, and make the notes now or later
- Asks you to confirm that everyone knows the call is recorded
- New: A ready message for the meeting chat that tells the class about the recording

| Shortcut | Windows | Mac |
|---|---|---|
| Voice on or off | Ctrl+Shift+M | Cmd+Shift+M |
| Mark this moment | Ctrl+Shift+B | Cmd+Shift+B |
| Ask a doubt | Ctrl+Shift+D | Cmd+Shift+D |

## 2. Make notes from other sources

- A video playing on your computer, such as a course player or a saved meeting
- A video link from YouTube, Vimeo and about 1,800 other sites
- Audio and video files: MP4, MOV, MKV, WEBM, MP3, WAV, M4A
- Documents: PDF, PowerPoint, Word, text and Markdown
- Subtitle files (SRT, VTT) and pictures (PNG, JPG)
- Several files from the same lecture can be used together
- Board lectures: saves the board when it is fullest, and removes the teacher from the picture where it can
- New: Slide capture ignores a webcam and other areas that never stop moving
- New: You can check the slide pictures and untick the wrong ones before the AI writes
- New: Uses a more accurate speech model when the computer has an NVIDIA graphics card
- New: Hindi and English mixed classes, as a trial

## 3. What is inside the notes PDF

- Overview, concept map and key ideas for each topic
- Slide and board pictures beside the text they belong to
- Formulas with every symbol explained, and full proofs where needed
- Diagrams, decision trees and code samples
- Every question asked in class, with the teacher's answer and a fuller answer
- Your own answers in class, with kind feedback
- Your typed doubts, each answered under its topic, with a line that says if the lecture covered it
- Worked problems in small steps, and new practice problems with solutions
- Side topics the lecture skipped, and links for further study
- A short summary at the end of every section
- Formula sheet, glossary and self-test quiz
- New: Quiz and flashcards are made from the full notes, so they cover the whole lecture

## 4. Other files you can make

- Summary PDF of the whole lecture, 5 pages at most
- Cheatsheet PDF, 3 pages at most
- Animated PowerPoint slides with a full explanation in the speaker notes
- Flashcards for Anki and Quizlet
- New: Phone pack, one file with the notes, cards and quiz that opens on a phone without internet
- New: Quiz file for Moodle, Canvas or a spreadsheet
- New: Subtitle files with the times of the recording
- Notes as a web page, and as a Markdown file you can edit

## 5. Use your notes later

- My notes keeps all your notes and recordings in one place
- Search every note by any word
- Ask a question about any past lecture, and the answer is saved
- Remake notes with a different depth or language, without listening again
- New: Remake keeps the slide times, your marked moments and the title
- New: Hear this plays the moment of the recording behind a topic, slide or question
- New: Notes open in the app's own window, and in your browser with one button
- New: Courses join the lectures of one subject into a revision guide, a formula sheet and a mixed test with up to 40 questions
- Make notes later from any saved recording
- Remove sends notes or recordings to the Trash, so you can bring them back

## 6. Choose the AI

- Claude or ChatGPT with your own plan, Gemini with a free key, a Claude key, or free local AI
- New: Each choice says what the notes are like, what it costs and where your lecture goes
- Changed: Gemini works with a key only. Google does not allow other apps to use the sign-in of a Google plan
- Automatic mode moves to the next AI if one fails
- Pick the model and effort for each AI, and test the connection with one button
- Basic notes are still made when no AI is ready

## 7. Settings and help

- Note depth: Deep, Standard or Quick
- Notes in any language, and automatic detection of the spoken language
- Your own extra instructions, such as "add exam tips for GATE"
- Choice of speech model, and of the folder where notes are kept
- An 8 step guided tour, and a Check setup button
- Try again button when making notes stops part way
- New: Try again keeps the finished parts, so the AI writes only what is missing
- New: A receipt shows how much was recorded, how much the notes cover and what failed
- New: Sample notes you can read before you connect an AI
- Installers for Windows, Mac with an Apple chip and Mac with an Intel chip

## 8. Privacy

- Recordings, transcripts and notes stay on your computer
- Speech is turned into text on your own computer
- Only lecture text and slide pictures go to the AI you choose
- With free local AI, nothing is sent to an online AI
- New: The Only on this computer lock blocks every online AI, also when the local AI fails

## 9. Known limits today

- Records all computer sound, not only the meeting app
- Meeting sound on a Mac needs macOS 14.2 or newer
- Windows and Mac show a security warning at install, because the app is not signed yet
- A Mac needs the recording permission again after each update
- Notes from free local AI are shorter and less deep
- The Microsoft Store and Apple signing steps are ready in the build, but they need your accounts and certificates

## 10. Built, but not tried on real computers yet

The automatic tests cover the code of these parts, but not the real thing. They still need a check in real use.

- Pause, the sound warning and Hear this on a real Windows PC and a real Mac
- Speech to text on a real graphics card
- Hindi and English mixed classes with real lectures
- Webcam and slide capture in a real Zoom, Teams or Meet call
- Quiz import in a real Moodle and Canvas
- The phone pack on a real phone
- Course guides, slide animations and doubt answers written by a real AI
- Signed installers and the Microsoft Store package
