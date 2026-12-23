// A short guided tour shown the first time the app is used, and any time from
// "Take the tour". Each step opens the right tab and highlights what it talks about.
(function () {
  const STEPS = [
    {
      tab: 'record', target: '.mode-pick', title: 'Record a class, meeting or video',
      body: `<p>Choose <b>A live class or meeting</b> for Teams, Zoom, Meet, Webex or any other app. Nothing joins your call.</p>
        <p>Choose <b>A video playing on my computer</b> for a recorded course you can only play, such as Udemy or GeeksforGeeks.
        Press Start, then press play.</p>`,
    },
    {
      tab: 'record', target: '#sources', title: 'Pick what to record',
      body: `<p>Pick the <b>whole screen</b>. Then slides, boards and code are caught even when windows move.</p>
        <p>Keep the lecture visible on screen. The app only sees what is on screen.</p>`,
    },
    {
      tab: 'record', target: '#mic-options', title: 'Your own voice and questions',
      body: `<p><b>Automatic</b> keeps what you say to the class when you ask or answer, and drops side talk.</p>
        <p>While recording, <kbd class="hk-mic"></kbd> switches your voice on or off, and <kbd class="hk-bm"></kbd> marks an
        important moment, such as an exam hint. Press <b>Pause</b> for a break and <b>Resume</b> after it.</p>
        <p>Have a doubt? Press <b>Ask</b> on the floating bar or <kbd class="hk-ask"></kbd> and type it. Your notes answer it
        under the right topic.</p>`,
    },
    {
      tab: 'files', target: '#drop', title: 'Make notes from files and links',
      body: `<p>Drop in a recording, slides, PDF, PowerPoint, Word, subtitles or pictures from the same lecture.</p>
        <p>Or paste a <b>YouTube or other video link</b>. The video's own captions are used when it has them.</p>`,
    },
    {
      tab: 'library', target: '#library', title: 'Use your notes later',
      body: `<p>Every PDF and recording is kept here. Get a short <b>Summary</b> or a <b>Cheatsheet</b> PDF, or press <b>Make slides</b>
        for animated PowerPoint slides to teach or learn from. <b>Open notes</b> lets you hear the moment behind a topic, and
        <b>New course</b> joins the lectures of one subject. <b>Ask</b> a question about a lecture, <b>Remake</b> the notes with another
        AI or depth, <b>Search</b> all notes, and download <b>flashcards</b> for Anki or Quizlet.</p>`,
    },
    {
      tab: 'settings', target: '#ai-cards', title: 'Choose the AI, model and effort',
      body: `<p>Press <b>Connect</b> on Claude or ChatGPT if you have a plan, use a <b>key</b> for Gemini or Claude, or set up the free AI on this
        computer. For private classes, turn on <b>Only on this computer</b>.</p>
        <p><b>Model</b> picks the version. <b>Effort</b> sets how long it thinks. Use High for maths and proofs, Medium for quick notes.
        Leave both on Default if unsure.</p>`,
    },
    {
      tab: null, target: '#ai-badge', title: 'Check which AI is ready',
      body: `<p>This badge shows which AI will write your next notes. If one stops halfway, the app moves to the next one by itself,
        and it always makes at least basic notes.</p>`,
    },
    {
      tab: 'record', target: null, title: 'Tips for the best notes',
      body: `<ul>
        <li>Board lectures with diagrams and code work best with Claude, ChatGPT or Gemini.</li>
        <li>Play recorded courses at 1.25x at most.</li>
        <li>Add your goal under Settings, Extra instructions, such as "I am preparing for GATE".</li>
        <li>Mute music and other videos while recording.</li>
      </ul><p>You can open this tour again any time with <b>Take the tour</b> at the top.</p>`,
    },
  ];

  const $ = (s) => document.querySelector(s);
  let i = 0;
  let lit = null;

  function light(el) {
    if (lit) lit.classList.remove('tour-hi');
    lit = el;
    if (el) {
      el.classList.add('tour-hi');
      el.scrollIntoView({ block: 'center', behavior: 'smooth' });
    }
  }

  function show() {
    const st = STEPS[i];
    if (st.tab) document.querySelector(`.tab[data-tab="${st.tab}"]`).click();
    $('#tour-count').textContent = `Step ${i + 1} of ${STEPS.length}`;
    $('#tour-title').textContent = st.title;
    $('#tour-body').innerHTML = st.body;
    const mod = window.__platform === 'darwin' ? 'Cmd' : 'Ctrl';
    $('#tour-body').querySelectorAll('.hk-mic').forEach((k) => { k.textContent = `${mod}+Shift+M`; });
    $('#tour-body').querySelectorAll('.hk-bm').forEach((k) => { k.textContent = `${mod}+Shift+B`; });
    $('#tour-body').querySelectorAll('.hk-ask').forEach((k) => { k.textContent = `${mod}+Shift+D`; });
    $('#tour-back').disabled = i === 0;
    $('#tour-next').textContent = i === STEPS.length - 1 ? 'Finish' : 'Next';
    // Wait a moment for the tab to show before highlighting inside it.
    setTimeout(() => light(st.target ? $(st.target) : null), 60);
  }

  function close() {
    light(null);
    $('#tour').classList.add('hidden');
    window.api.setSettings({ toured: true });
    document.querySelector('.tab[data-tab="record"]').click();
  }

  window.startTour = function startTour() {
    i = 0;
    $('#tour').classList.remove('hidden');
    show();
  };
  window.tourSteps = STEPS.length;
  $('#tour-next').onclick = () => { if (i < STEPS.length - 1) { i += 1; show(); } else close(); };
  $('#tour-back').onclick = () => { if (i > 0) { i -= 1; show(); } };
  $('#tour-skip').onclick = close;
  $('#tour-open').onclick = () => window.startTour();
  document.addEventListener('keydown', (e) => {
    if ($('#tour').classList.contains('hidden')) return;
    if (e.key === 'Escape') close();
    if (e.key === 'ArrowRight') $('#tour-next').click();
    if (e.key === 'ArrowLeft') $('#tour-back').click();
  });
})();
