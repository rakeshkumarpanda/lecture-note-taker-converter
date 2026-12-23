/* global api */
// The floating recording bar. It shows state from the main window and sends
// clicks back to it, because the recorder lives in the main window.
const mic = document.getElementById('mic');
const label = document.getElementById('mic-label');
const lvl = document.getElementById('lvl');
const time = document.getElementById('t');
const pause = document.getElementById('pause');

function fmt(sec) {
  sec = Math.floor(sec || 0);
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  const mm = String(m).padStart(2, '0'), ss = String(s).padStart(2, '0');
  return h ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

// Ask: a text box opens under the bar. Enter adds the question and closes it again.
const ask = document.getElementById('ask');
const askRow = document.getElementById('ask-row');
const askText = document.getElementById('ask-text');
let elapsed = 0;
let asked = 0;
let askedAt = null; // when typing began
let savedTimer = null;

function openAsk(open) {
  askRow.classList.toggle('hidden', !open);
  ask.setAttribute('aria-expanded', String(open));
  api.miniAskOpen(open);
  if (open) askText.focus();
}
function addQuestion() {
  const text = askText.value.trim();
  if (!text) return false;
  api.miniQuestion({ text, time: askedAt === null ? elapsed : askedAt });
  askText.value = '';
  askedAt = null;
  ask.textContent = 'Saved';
  clearTimeout(savedTimer);
  savedTimer = setTimeout(() => { savedTimer = null; ask.textContent = asked ? `Ask (${asked})` : 'Ask'; }, 1200);
  return true;
}
askText.addEventListener('input', () => {
  if (!askText.value.trim()) askedAt = null;
  else if (askedAt === null) askedAt = elapsed;
  // Sent while typing too, so pressing Stop elsewhere does not lose it.
  api.miniQuestion({ text: askText.value, time: askedAt || 0, draft: true });
});
askText.addEventListener('keydown', (e) => { if (e.key === 'Escape') openAsk(false); });
askRow.addEventListener('submit', (e) => { e.preventDefault(); addQuestion(); openAsk(false); });
ask.onclick = () => openAsk(askRow.classList.contains('hidden'));
api.onOpenAsk(() => openAsk(true));

api.onRecState((st) => {
  mic.checked = Boolean(st.micOn);
  mic.disabled = !st.hasMic;
  label.textContent = !st.hasMic ? 'No mic found' : st.micOn ? 'My voice: ON' : st.auto ? 'My voice: AUTO' : 'My voice: OFF';
  document.body.classList.toggle('on', Boolean(st.micOn));
  time.textContent = fmt(st.elapsed);
  document.body.classList.toggle('paused', Boolean(st.paused));
  pause.textContent = st.paused ? 'Resume' : 'Pause';
  const quiet = document.getElementById('quiet');
  quiet.classList.toggle('hidden', !st.quiet);
  quiet.textContent = st.quiet || '';
  pause.title = st.paused ? 'Continue in the same recording' : 'Pause for a break';
  document.getElementById('dot').title = st.paused ? 'Paused' : 'Recording';
  elapsed = st.elapsed || 0;
  asked = st.doubts || 0;
  if (!savedTimer) ask.textContent = asked ? `Ask (${asked})` : 'Ask';
  lvl.style.width = `${Math.round((st.micOn ? st.micLevel || 0 : 0) * 100)}%`;
});

mic.addEventListener('change', () => api.miniAction(mic.checked ? 'mic-on' : 'mic-off'));
document.getElementById('mark').onclick = () => api.miniAction('bookmark');
pause.onclick = () => api.miniAction('pause');
document.getElementById('stop').onclick = () => { addQuestion(); api.miniAction('stop'); };
document.getElementById('show').onclick = () => api.miniAction('show');
