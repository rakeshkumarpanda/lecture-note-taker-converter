// Runs beside a notes page in the app's own notes window. It adds a "Hear this"
// button to topics, slides and questions, and a small player at the bottom.
// The page's own file is not changed, so the PDF and the browser view stay the same.
const { ipcRenderer } = require('electron');

const STYLE = `
.lnc-hear { font: 600 12px/1 system-ui, sans-serif; color: #174ea6; background: #e8f0fe; border: 0; border-radius: 999px;
  padding: 6px 10px; margin-left: 10px; cursor: pointer; vertical-align: middle; white-space: nowrap; }
.lnc-hear:hover { background: #d2e3fc; }
.lnc-hear.slide { display: block; margin: -4px auto 14px; }
.lnc-bar { position: fixed; left: 0; right: 0; bottom: 0; display: flex; gap: 12px; align-items: center; padding: 8px 16px;
  background: #202124; color: #fff; font: 13px/1.3 system-ui, sans-serif; z-index: 9; }
.lnc-bar audio { flex: 1; height: 36px; min-width: 0; }
.lnc-bar button { font: inherit; color: #fff; background: #3c4043; border: 0; border-radius: 6px; padding: 8px 12px; cursor: pointer; margin-left: auto; }
body { padding-bottom: 80px !important; }`;

const clock = (s) => {
  const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, x = String(Math.floor(s % 60)).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${x}` : `${String(m).padStart(2, '0')}:${x}`;
};

window.addEventListener('DOMContentLoaded', async () => {
  const make = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text) e.textContent = text; return e; };
  const style = make('style');
  style.textContent = STYLE;
  document.head.append(style);
  const { moments: m, browser: canOpen } = await ipcRenderer.invoke('viewer:moments');
  if (!m && !canOpen) return;
  const bar = make('div', 'lnc-bar');
  const words = make('span');
  words.setAttribute('role', 'status');
  const browser = make('button', '', 'Open in browser');
  browser.onclick = () => ipcRenderer.invoke('viewer:browser');
  bar.append(words, browser);
  document.body.append(bar);

  if (!m) { words.textContent = 'Notes'; return; }
  words.textContent = 'Press "Hear this" to listen to that moment.';
  let audio = null;
  async function hear(t) {
    if (m.web) { ipcRenderer.invoke('viewer:web', t); return; }
    if (!audio) {
      words.textContent = 'Getting the recording ready…';
      const r = await ipcRenderer.invoke('viewer:sound');
      if (!r.ok) { words.textContent = r.error; return; }
      if (!audio) {
        audio = make('audio');
        audio.controls = true;
        audio.src = r.url;
        audio.onerror = () => { words.textContent = 'This recording could not be played.'; };
        bar.insertBefore(audio, browser);
      }
    }
    words.textContent = `From ${clock(t)}`;
    audio.currentTime = t;
    audio.play().catch(() => {});
  }
  const button = (t, where, cls = '') => {
    const b = make('button', `lnc-hear ${cls}`, `▶ Hear this, ${clock(t)}`);
    b.type = 'button';
    b.onclick = (e) => { e.preventDefault(); hear(t); };
    where(b);
  };
  for (const [id, t] of Object.entries(m.topics)) {
    const h = document.getElementById(id);
    if (h) button(t, (b) => h.append(b));
  }
  for (const [src, t] of Object.entries(m.slides)) {
    for (const img of document.querySelectorAll('img')) if (img.getAttribute('src') === src) button(t, (b) => img.after(b), 'slide');
  }
  for (const [n, t] of Object.entries(m.questions)) {
    const mark = document.getElementById(`my-question-${n}`);
    const p = mark && mark.closest('p') ? mark.closest('p').nextElementSibling : null;
    if (p) button(t, (b) => p.append(b));
  }
});
