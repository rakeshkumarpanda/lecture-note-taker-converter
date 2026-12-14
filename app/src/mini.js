/* global api */
// The floating recording bar. It shows state from the main window and sends
// clicks back to it, because the recorder lives in the main window.
const mic = document.getElementById('mic');
const label = document.getElementById('mic-label');
const lvl = document.getElementById('lvl');
const time = document.getElementById('t');

function fmt(sec) {
  sec = Math.floor(sec || 0);
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  const mm = String(m).padStart(2, '0'), ss = String(s).padStart(2, '0');
  return h ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

api.onRecState((st) => {
  mic.checked = Boolean(st.micOn);
  mic.disabled = !st.hasMic;
  label.textContent = !st.hasMic ? 'No mic found' : st.micOn ? 'My voice: ON' : st.auto ? 'My voice: AUTO' : 'My voice: OFF';
  document.body.classList.toggle('on', Boolean(st.micOn));
  time.textContent = fmt(st.elapsed);
  lvl.style.width = `${Math.round((st.micOn ? st.micLevel || 0 : 0) * 100)}%`;
});

mic.addEventListener('change', () => api.miniAction(mic.checked ? 'mic-on' : 'mic-off'));
document.getElementById('mark').onclick = () => api.miniAction('bookmark');
document.getElementById('stop').onclick = () => api.miniAction('stop');
document.getElementById('show').onclick = () => api.miniAction('show');
