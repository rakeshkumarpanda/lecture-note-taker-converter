/* global api, LectureRecorder */
const $ = (s) => document.querySelector(s);
const $$ = (s) => Array.from(document.querySelectorAll(s));

const state = {
  info: null,
  sourceId: null,
  recorder: null,
  bookmarks: [],
  doubts: [],
  timer: null,
  voiceSpans: [],
  files: [],
  busy: false,
  lastResult: null,
};

function toast(msg, ms = 3500) {
  const t = $('#toast');
  t.textContent = msg;
  t.classList.remove('hidden');
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.add('hidden'), ms);
}

function fmt(sec) {
  sec = Math.floor(sec);
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  const mm = String(m).padStart(2, '0'), ss = String(s).padStart(2, '0');
  return h ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

// ------------------------------------------------------------ tabs
$$('.tab').forEach((b) => b.addEventListener('click', () => {
  $$('.tab').forEach((x) => x.classList.toggle('active', x === b));
  $$('.panel').forEach((p) => p.classList.toggle('active', p.id === `tab-${b.dataset.tab}`));
  if (b.dataset.tab === 'library') loadLibrary();
  if (b.dataset.tab === 'settings') { renderAiCards(); autoCheckChosen(); }
  if (b.dataset.tab === 'record' && !state.recorder) loadSources();
}));

// ------------------------------------------------------------ AI badge
async function refreshBadge() {
  const badge = $('#ai-badge');
  const r = await api.doctor();
  if (!r.ok) {
    badge.textContent = r.code === 'NO_PYTHON' ? 'Setup needed' : 'Engine problem';
    badge.className = 'badge warn';
    badge.title = r.error;
    return r;
  }
  const ai = r.report.ai;
  const settings = await api.getSettings();
  const order = settings.localOnly ? ['ollama'] : settings.backend === 'auto' ? AI_ORDER : [settings.backend];
  const only = settings.localOnly ? 'Only on this computer: ' : 'Notes AI: ';
  const first = order.find((k) => ai[k] && ai[k].ready);
  if (settings.backend === 'none') {
    badge.textContent = `${only}off`; badge.className = 'badge warn';
  } else if (first) {
    badge.textContent = only + AI_CARDS.find((c) => c.key === first).short;
    badge.className = 'badge ok';
    badge.title = ai[first].label + ' ' + ai[first].detail;
  } else {
    badge.textContent = settings.localOnly ? 'Only on this computer: no AI yet' : 'No AI found: basic notes only';
    badge.className = 'badge warn';
    badge.title = Object.values(ai).map((a) => `${a.label}: ${a.detail}`).join('\n');
  }
  if (String(r.report.speech_to_text).startsWith('missing')) {
    badge.textContent += ' · speech to text missing';
    badge.className = 'badge warn';
  }
  return r;
}

// ------------------------------------------------------------ AI accounts
const AI_ORDER = ['claude-code', 'chatgpt', 'gemini', 'ollama', 'anthropic-api'];
// Three equal ways to get an AI. Each card says what the notes are like, what it costs and where the lecture goes.
const AI_GROUPS = [
  { title: 'Sign in with a plan you pay for', keys: ['claude-code', 'chatgpt'],
    note: 'No extra cost, but each plan has a limit on how much you can use. A long class can use a good part of it.' },
  { title: 'Use a key', keys: ['gemini', 'anthropic-api'],
    note: 'A key is a long password from the AI company. It works without a plan. The key is stored encrypted on this computer.' },
  { title: 'Run it on this computer', keys: ['ollama'],
    note: 'Free and private. Nothing from your lecture leaves this computer.' },
];
const AI_CARDS = [
  { key: 'claude-code', tool: 'claude', title: 'Claude', short: 'Claude (plan)',
    about: 'Claude Pro or Max plan. Best for deep notes and maths. Your lecture text and slides go to Anthropic.' },
  { key: 'chatgpt', tool: 'codex', title: 'ChatGPT', short: 'ChatGPT (plan)',
    about: 'ChatGPT Plus, Pro, Business or Edu plan. Strong notes. Your lecture text and slides go to OpenAI.' },
  { key: 'gemini', tool: 'gemini', title: 'Gemini', short: 'Gemini (key)',
    about: 'The key is free, with a daily limit. Good notes. With a free key Google may use what you send to improve its products, and people may read it. Do not use it for private classes.' },
  { key: 'anthropic-api', tool: null, title: 'Claude key', short: 'Claude (key)',
    about: 'You pay Anthropic for what you use. As a rough guess, US$1 to US$2 for a one hour class with Sonnet and deep notes. Same quality as the plan.' },
  { key: 'ollama', tool: 'ollama', title: 'Free local AI', short: 'Free local AI', local: true,
    about: 'Uses Ollama. Slower, with simpler notes and more mistakes in maths and proofs. Works best with 16 GB of memory or a graphics card.' },
];
const aiBusy = new Set();
// Where each AI keeps its chosen model and effort in Settings.
const AI_PICK = {
  'claude-code': { model: 'claudeModel', effort: 'claudeEffort' },
  chatgpt: { model: 'chatgptModel', effort: 'chatgptEffort' },
  gemini: { model: 'geminiModel', effort: null },
  ollama: { model: 'ollamaModel', effort: 'ollamaThink', effortName: 'Thinking' },
  'anthropic-api': { model: 'anthropicModel', effort: 'anthropicEffort' },
};

function pickerHtml(c, settings, models, prefix) {
  const pick = AI_PICK[c.key];
  const info = (models && models[c.key]) || { models: [], efforts: [] };
  const cur = settings[pick.model] || '';
  const list = [...info.models];
  if (cur && !list.some((m) => m.id === cur)) list.push({ id: cur, label: cur });
  const opts = list.map((m) => `<option value="${esc(m.id)}" ${cur === m.id ? 'selected' : ''}>${esc(m.label)}</option>`).join('');
  let html = `<div class="pick"><label>Model
      <select data-pick="${pick.model}" data-model><option value="">Default</option>${opts}
        <option value="__other">Other, type a name…</option></select>
      <input type="text" class="hidden" data-other="${pick.model}" placeholder="Model name, then press Enter" spellcheck="false"></label>`;
  if (pick.effort && info.efforts.length) {
    const cur = settings[pick.effort] || '';
    html += `<label>${pick.effortName || 'Effort'}
      <select data-pick="${pick.effort}"><option value="">Default</option>${info.efforts.map((e) =>
      `<option value="${esc(e.id)}" ${cur === e.id ? 'selected' : ''}>${esc(e.label)}</option>`).join('')}</select></label>`;
  }
  return html + '</div>';
}
document.addEventListener('change', async (e) => {
  const other = e.target.closest('[data-other]');
  if (other) {
    const name = other.value.trim();
    if (!name) return;
    await api.setSettings({ [other.dataset.other]: name });
    toast('Saved. The next notes use this choice.', 2000);
    renderAiCards();
    return;
  }
  const el = e.target.closest('[data-pick]');
  if (!el) return;
  if (el.value === '__other') {
    const box = el.parentElement.querySelector('[data-other]');
    box.classList.remove('hidden');
    box.focus();
    return;
  }
  await api.setSettings({ [el.dataset.pick]: el.value.trim() });
  // Keep the copy on the other screen in step.
  $$(`[data-pick="${el.dataset.pick}"]`).forEach((o) => { if (o !== el) o.value = el.value.trim(); });
  toast('Saved. The next notes use this choice.', 2000);
});

function aiLogBoxes() { return [$('#ai-log'), $('#welcome-log')]; }
function aiLog(line) {
  for (const box of aiLogBoxes()) {
    box.classList.remove('hidden');
    box.textContent = (box.textContent + '\n' + line).trim().split('\n').slice(-12).join('\n');
  }
}
api.onAiLog((ev) => aiLog(ev.line));
api.onToast((msg) => toast(msg, 9000));

// The small "paste your Gemini key" box shown on the Gemini card after Connect.
let geminiKeyOpen = false;
function showGeminiKeyBox(open) { geminiKeyOpen = open; renderAiCards(); }
document.addEventListener('click', async (e) => {
  if (!e.target.closest('.gemini-key-save')) return;
  const box = e.target.closest('.gemini-key');
  const val = box.querySelector('input').value.trim();
  if (!val) { toast('Paste the key first.', 4000); return; }
  await api.setSettings({ geminiKey: val });
  geminiKeyOpen = false;
  aiLog('Gemini key saved. Testing Gemini…');
  await testConnection('gemini');
  refreshBadge();
});

// Live connection check: green when the AI answered, red when it did not.
const conn = JSON.parse(localStorage.getItem('lnc-conn') || '{}');
async function testConnection(key, quiet = false) {
  const card = AI_CARDS.find((c) => c.key === key);
  conn[key] = { state: 'checking', at: Date.now() };
  renderAiCards();
  let r;
  try { r = card.tool ? await api.aiTest(card.tool) : { ok: false, message: 'Nothing to test.' }; }
  catch (e) { r = { ok: false, message: e.message }; }
  conn[key] = { state: r.ok ? 'ok' : 'bad', message: r.message, at: Date.now() };
  localStorage.setItem('lnc-conn', JSON.stringify(conn));
  if (!quiet || !r.ok) { aiLog(r.message); toast(r.message, 7000); }
  renderAiCards();
  return r;
}
// When Settings opens, the chosen AI is checked again if its last check is over 10 minutes old.
async function autoCheckChosen() {
  const st = await api.getSettings();
  if (st.localOnly) return;
  const card = AI_CARDS.find((c) => c.key === st.backend && c.tool && c.tool !== 'ollama');
  if (!card) return;
  const tools = await api.aiTools();
  const t = tools.find((x) => x.name === card.tool);
  if (!t || !t.installedByApp) return;
  const c = conn[card.key];
  if (c && (c.state === 'checking' || Date.now() - c.at < 10 * 60 * 1000)) return;
  testConnection(card.key, true);
}
function connHtml(key) {
  const c = conn[key];
  if (!c) return '<div class="conn"><span class="dot"></span><span>Not tested yet</span></div>';
  const ago = Math.max(0, Math.round((Date.now() - c.at) / 60000));
  const when = ago < 1 ? 'just now' : ago < 60 ? `${ago} min ago` : new Date(c.at).toLocaleString();
  if (c.state === 'checking') return '<div class="conn checking"><span class="dot"></span><span>Checking the connection…</span></div>';
  const label = c.state === 'ok' ? `Connected, checked ${when}` : `Not connected, checked ${when}`;
  return `<div class="conn ${c.state}" title="${esc(c.message || '')}"><span class="dot"></span><span>${label}</span></div>`;
}

// Sign-in helpers: a box for the code from the web page, and Cancel.
const codeOpen = new Set();
api.onAiEvent((ev) => {
  const card = AI_CARDS.find((c) => c.tool === ev.name);
  if (!card) return;
  if (ev.type === 'need-code') {
    codeOpen.add(card.key);
    aiLog(`If the ${card.title} page shows a code, copy it and paste it into the box on the ${card.title} card.`);
  }
  if (ev.type === 'login-done') codeOpen.delete(card.key);
  renderAiCards();
});
document.addEventListener('click', async (e) => {
  const send = e.target.closest('.login-code-send');
  if (send) {
    const box = send.closest('.login-code');
    const code = box.querySelector('input').value.trim();
    if (!code) { toast('Paste the code first.', 4000); return; }
    const ok = await api.aiLoginCode(box.dataset.tool, code);
    aiLog(ok ? 'Code sent. Finishing sign in…' : 'The sign in had already stopped. Press Sign in again.');
    codeOpen.delete(box.dataset.key);
    renderAiCards();
    return;
  }
  const cancel = e.target.closest('.login-cancel');
  if (cancel) {
    await api.aiCancel(cancel.dataset.tool);
    aiLog('Sign in cancelled.');
  }
});

function plural(n, word) { return `${n} ${word}${n === 1 ? '' : 's'}`; }

async function renderAiCards() {
  const [tools, settings, doc, models] = await Promise.all([api.aiTools(), api.getSettings(), api.doctor(),
    api.aiModels().catch(() => null)]);
  const ai = doc.ok ? doc.report.ai : {};
  const byTool = Object.fromEntries(tools.map((t) => [t.name, t]));
  const locked = Boolean(settings.localOnly);
  const card = (c, prefix) => {
    const st = ai[c.key] || { ready: false, detail: doc.ok ? 'unknown' : 'notes engine not ready' };
    // Only a copy set up by this app counts. Its sign-in belongs to this app.
    const installed = Boolean(c.tool && byTool[c.tool] && byTool[c.tool].installedByApp) || (!byTool[c.tool] && !/not installed/.test(st.detail));
    let state; let buttons = '';
    if (st.ready) state = '<span class="state ok">Ready</span>';
    else if (c.tool && byTool[c.tool] && !installed) state = '<span class="state">Not installed</span>';
    else state = `<span class="state">${c.key === 'gemini' ? 'Key needed' : byTool[c.tool] ? 'Sign in needed' : 'Not set up'}</span>`;
    const busy = aiBusy.has(c.key);
    if (byTool[c.tool]) {
      if (!installed) buttons += `<button class="primary" data-ai="login" data-key="${c.key}" ${busy ? 'disabled' : ''}>${busy ? 'Connecting…' : c.key === 'gemini' ? 'Get a free key' : 'Connect'}</button>`;
      else if (!st.ready) buttons += `<button class="primary" data-ai="login" data-key="${c.key}" ${busy ? 'disabled' : ''}>${busy ? 'Opening the page…' : c.key === 'gemini' ? 'Get a free key' : 'Sign in'}</button>`;
      if (busy && c.key !== 'gemini') buttons += `<button class="ghost login-cancel" data-tool="${c.tool}">Cancel</button>`;
      else buttons += `<button class="link" data-ai="login" data-key="${c.key}">${c.key === 'gemini' ? 'Change key' : 'Switch account'}</button>`;
      if (installed && !busy) buttons += `<button class="ghost" data-ai="test" data-key="${c.key}" ${conn[c.key] && conn[c.key].state === 'checking' ? 'disabled' : ''}>Test connection</button>`;
    } else if (c.key === 'ollama' && !st.ready) {
      buttons += `<button class="primary" data-ai="install" data-key="ollama" ${busy ? 'disabled' : ''}>${busy ? 'Downloading…' : 'Set up free AI'}</button>`;
    } else if (c.key === 'anthropic-api') {
      buttons += `<button class="ghost" data-ai="key" data-key="${c.key}">${settings.hasApiKey ? 'Change key' : 'Enter key'}</button>`;
    }
    if (locked && !c.local) {
      return `<div class="ai-card off"><h4>${esc(c.title)} <span class="state">Off</span></h4>
        <div class="muted small">Not used while only this computer is allowed.</div></div>`;
    }
    const chosen = settings.backend === c.key;
    buttons += chosen ? '<span class="chosen-tag">Chosen</span>'
      : `<button class="ghost" data-ai="use" data-key="${c.key}">Use this</button>`;
    return `<div class="ai-card ${chosen ? 'chosen' : ''}"><h4>${esc(c.title)} ${state}</h4>
      <div class="muted small">${esc(c.about)}</div>
      ${st.ready ? '' : `<div class="small">${esc(st.detail)}</div>`}
      ${byTool[c.tool] && installed ? connHtml(c.key) : ''}
      ${pickerHtml(c, settings, models, prefix)}
      ${codeOpen.has(c.key) ? `<div class="login-code" data-tool="${c.tool}" data-key="${c.key}">
        <label class="small">After you press Authorize, the ${esc(c.title)} page shows a code. Copy it and paste it here.
        <input type="text" placeholder="Paste the code" autocomplete="off" spellcheck="false"></label>
        <button class="primary login-code-send">Finish sign in</button></div>` : ''}
      ${c.key === 'gemini' && (geminiKeyOpen || (installed && !st.ready)) ? `<div class="gemini-key"><label class="small">Gemini key
        <input type="password" placeholder="Paste the key from Google AI Studio" autocomplete="off"></label>
        <button class="ghost gemini-key-save">Save key</button></div>` : ''}
      <div class="actions">${buttons}</div></div>`;
  };
  const build = (prefix) => AI_GROUPS.map((g) => `<div class="ai-group"><h4>${esc(g.title)}</h4><p class="muted small">${esc(g.note)}</p>
    <div class="ai-cards">${g.keys.map((k) => card(AI_CARDS.find((c) => c.key === k), prefix)).join('')}</div></div>`).join('')
    + `<div class="ai-group"><h4>Let the app choose</h4><div class="ai-cards"><div class="ai-card ${settings.backend === 'auto' ? 'chosen' : ''}"><h4>Automatic</h4>
      <div class="muted small">${locked ? 'Uses the free local AI, the only one allowed now.' : 'Uses the first one that is ready, in this order: Claude, ChatGPT, Gemini, free local AI, Claude key.'}</div>
      <div class="actions">${settings.backend === 'auto' ? '<span class="chosen-tag">Chosen</span>' : '<button class="ghost" data-ai="use" data-key="auto">Use this</button>'}</div></div></div></div>`;
  $('#ai-cards').innerHTML = build('s');
  $('#welcome-cards').innerHTML = build('w');
  $('#s-backend').value = settings.backend;
}

async function aiAction(action, key) {
  const card = AI_CARDS.find((c) => c.key === key);
  if (action === 'use') {
    await api.setSettings({ backend: key });
  } else if (action === 'key') {
    document.querySelector('[data-tab=settings]').click();
    $('#welcome').classList.add('hidden');
    $('#s-apiKey').focus();
    return;
  } else if (action === 'test') {
    await testConnection(key);
  } else if (action === 'login' && key === 'gemini') {
    aiBusy.add(key); renderAiCards();
    try {
      aiLog('Setting up Gemini, then opening Google AI Studio in your browser…');
      await api.aiGeminiWeb();
      aiLog('Sign in with your Google account on the page that opened. Press "Create API key", copy it, paste it into "Gemini key" on this card and press Save key. The key is free.');
      showGeminiKeyBox(true);
      await api.setSettings({ backend: key });
    } catch (e) {
      aiLog(e.message);
    } finally {
      aiBusy.delete(key);
    }
  } else if (action === 'install' || action === 'login') {
    aiBusy.add(key); renderAiCards();
    try {
      if (action === 'install') {
        aiLog(key === 'ollama' ? 'Setting up free local AI…' : `Installing ${card.title}. This takes a minute or two.`);
        const r = await api.aiInstall(card.tool);
        if (!r.ok) { aiLog(r.error); toast(r.error, 7000); return; }
        if (key === 'ollama') { aiLog('Free local AI is ready.'); await api.setSettings({ backend: 'auto' }); return; }
        aiLog(`${card.title} is installed. Opening sign in.`);
      }
      aiLog(`Sign in to ${card.title} in the browser window that opens, then come back here.`);
      const r = await api.aiLogin(card.tool);
      if (r && r.error) { aiLog(r.error); toast(r.error, 7000); return; }
      await api.setSettings({ backend: key });
      if (r && r.ok) {
        aiLog(`Signed in. Testing ${card.title}…`);
        await testConnection(key);
      }
    } finally {
      aiBusy.delete(key);
    }
  }
  await renderAiCards();
  refreshBadge();
}
document.addEventListener('click', (e) => {
  const b = e.target.closest('button[data-ai]');
  if (b) aiAction(b.dataset.ai, b.dataset.key);
});

// ------------------------------------------------------------ welcome
async function showWelcome() {
  const w = $('#welcome');
  w.classList.remove('hidden');
  const perm = $('#welcome-perm-text');
  if (state.info.platform === 'darwin' && state.info.screenAccess !== 'granted') {
    perm.textContent = 'Your Mac asks once. Turn on Lecture Notes Converter under Screen Recording, then reopen the app.';
    $('#welcome-perm-btn').classList.remove('hidden');
  } else {
    perm.textContent = state.info.platform === 'darwin' ? 'Already allowed.' : 'Nothing to do on this computer.';
  }
  renderAiCards();
}
$('#welcome-sample').onclick = () => api.openSample();
$('#welcome-perm-btn').onclick = () => api.openPrivacy();
$('#welcome-done').onclick = async () => {
  await api.setSettings({ welcomed: true });
  $('#welcome').classList.add('hidden');
  refreshBadge();
  const s = await api.getSettings();
  if (!s.toured && window.startTour) window.startTour();
};

// ------------------------------------------------------------ record tab
async function loadSources() {
  const box = $('#sources');
  box.innerHTML = '<p class="muted">Looking for screens and windows…</p>';
  let list = [];
  try {
    list = await api.listSources();
  } catch (e) {
    if (state.info && state.info.platform === 'darwin') {
      box.innerHTML = `<p class="muted">Your Mac did not let the app see the screens. This often happens after an update, even when the switch for Lecture Notes Converter is already on. Press <b>Fix and restart</b>. The app clears the old permission and restarts. When the Mac asks, press Allow, then reopen the app once more.</p>
        <button id="reset-screen">Fix and restart</button>
        <button class="ghost" id="open-privacy">Open Screen Recording settings</button>
        <p class="muted small">Details: ${esc(e.message)}</p>`;
      $('#reset-screen').onclick = () => api.resetScreenAccess();
      $('#open-privacy').onclick = () => api.openPrivacy();
    } else {
      box.innerHTML = `<p class="muted">Could not list screens: ${esc(e.message)}.</p>`;
    }
    return;
  }
  box.innerHTML = '';
  // Meeting windows first, then screens, then the rest
  const isMeeting = (n) => /zoom|teams|meet|webex|skype|slack|discord|chrome|edge|firefox|safari/i.test(n);
  list.sort((a, b) => (isMeeting(b.name) - isMeeting(a.name)) || (a.kind === 'screen' ? -1 : 1));
  for (const s of list) {
    const el = document.createElement('button');
    el.className = 'source' + (s.id === state.sourceId ? ' selected' : '');
    el.innerHTML = `<img src="${s.thumb}" alt=""><span title="${esc(s.name)}">${s.kind === 'screen' ? 'Whole screen: ' : ''}${esc(s.name)}</span>`;
    el.onclick = () => {
      state.sourceId = s.id;
      $$('.source').forEach((x) => x.classList.toggle('selected', x === el));
      updateStart();
    };
    box.appendChild(el);
  }
  if (!state.sourceId && list.length) {
    const firstScreen = list.find((s) => s.kind === 'screen') || list[0];
    state.sourceId = firstScreen.id;
    const idx = list.indexOf(firstScreen);
    box.children[idx].classList.add('selected');
  }
  updateStart();
}

function updateStart() {
  $('#rec-start').disabled = !(state.sourceId && $('#consent').checked) || Boolean(state.recorder);
  const hint = $('#rec-hint');
  if (!$('#consent').checked) hint.textContent = 'Tick the box above first.';
  else if (!state.sourceId) hint.textContent = 'Choose a screen or window.';
  else hint.textContent = 'Tip: choosing the whole screen catches slides even when the meeting window moves.';
}
$('#consent').addEventListener('change', updateStart);
$('#refresh-sources').onclick = loadSources;

function setMicButton() {
  const rec = state.recorder;
  const on = Boolean(rec && rec.micOn);
  $('#mic-switch').checked = on;
  $('#voice-box').classList.toggle('on', on);
  $('#voice-state').textContent = rec && !rec.hasMic ? 'No mic found'
    : rec && rec.auto && !on ? 'My voice: Automatic' : `Capture my voice: ${on ? 'ON' : 'OFF'}`;
  $('#voice-mode-help').textContent = rec && rec.auto
    ? 'Just unmute in your meeting as usual. What you say to the meeting is kept and side talk is dropped. Switch on to keep everything you say for a while.'
    : 'Switch on before you ask or answer, and off after.';
  pushState();
}

function setMic(on) {
  const rec = state.recorder;
  if (!rec || !rec.setMic(on)) return;
  // Keep a log of when the voice switch was on, saved with the recording.
  const t = rec.elapsed();
  if (on) state.voiceSpans.push({ start: t, end: null });
  else if (state.voiceSpans.length && state.voiceSpans.at(-1).end === null) state.voiceSpans.at(-1).end = t;
  setMicButton();
}

let lastMicLevel = 0;
function pushState() {
  const rec = state.recorder;
  api.pushState(rec
    ? { recording: true, micOn: Boolean(rec.micOn), auto: Boolean(rec.auto), hasMic: Boolean(rec.hasMic), paused: rec.paused, quiet: state.quiet, elapsed: rec.elapsed(), micLevel: lastMicLevel, doubts: state.doubts.length }
    : { recording: false, micOn: false, hasMic: false, elapsed: 0, micLevel: 0 });
}

// Pause for a break. Everything stays in one recording, and the break is left out.
function setPaused(on) {
  const rec = state.recorder;
  if (!rec) return;
  rec.setPaused(on);
  showPaused();
}
function showPaused() {
  const on = Boolean(state.recorder && state.recorder.paused);
  $('#rec-live').classList.toggle('paused', on);
  $('#rec-state').textContent = on ? 'Paused' : 'Recording';
  $('#rec-pause').textContent = on ? 'Resume' : 'Pause';
  $('#rec-pause').className = on ? 'primary' : 'ghost';
  $('#rec-paused-help').classList.toggle('hidden', !on);
  $('#rec-live-help').classList.toggle('hidden', on);
  pushState();
}

function recMode() {
  return (document.querySelector('input[name=recmode]:checked') || {}).value || 'meeting';
}
function applyRecMode() {
  const playback = recMode() === 'playback';
  $('#mic-options').classList.toggle('hidden', playback);
  $('#consent-copy').classList.toggle('hidden', playback);
  $('#consent-text').textContent = playback
    ? 'I have the right to use this video for my own study notes.'
    : 'Everyone on this call knows it is being recorded, or I have the right to record it.';
  $('#rec-title').placeholder = playback ? 'For example: Machine Learning course, lesson 3' : 'For example: Data Structures, week 5';
  $('#rec-start').textContent = playback ? 'Start recording, then press play' : 'Start recording';
}
document.querySelectorAll('input[name=recmode]').forEach((r) => r.addEventListener('change', applyRecMode));

// Says so when nothing has been heard for a long time, here and on the floating bar.
function checkSound(rec, silent) {
  let text = '';
  if (silent && !rec.hasMeetingAudio) text = 'The computer sound is not being recorded.';
  else if (silent) text = `No meeting sound for ${plural(Math.floor(silent / 60), 'minute')}. Check it if the class is still talking.`;
  if (text === state.quiet) return;
  state.quiet = text;
  $('#rec-quiet').textContent = text;
  $('#rec-quiet').classList.toggle('hidden', !text);
  pushState();
}

async function startRecording() {
  // A video playing on this computer needs no mic at all.
  const playback = recMode() === 'playback';
  const micMode = playback ? 'off' : ((document.querySelector('input[name=mic]:checked') || {}).value || 'auto');
  state.micMode = micMode;
  state.recMode = recMode();
  const watch = new SoundWatch();
  state.quiet = '';
  const rec = new LectureRecorder({
    onLevel: (m, mic) => {
      lastMicLevel = mic;
      // With "Always include my mic" the class may be in the room, so the mic counts too.
      checkSound(rec, watch.update(micMode === 'always' ? Math.max(m, mic) : m, rec.paused, performance.now() / 1000));
      $('#meter-meeting').style.width = `${Math.round(m * 100)}%`;
      $('#meter-mic').style.width = `${Math.round(mic * 100)}%`;
    },
  });
  rec.onEnded = () => stopRecording(true);
  try {
    const r = await rec.start({ title: $('#rec-title').value.trim(), sourceId: state.sourceId, micMode });
    state.recorder = rec;
    rec.hasMic = r.hasMic;
    state.bookmarks = [];
    window.doubts.reset();
    state.voiceSpans = rec.micOn ? [{ start: 0, end: null }] : [];
    $('#bookmark-list').innerHTML = '';
    $('#rec-setup').classList.add('hidden');
    $('#rec-live').classList.remove('hidden');
    $('#mic-switch').disabled = !r.hasMic;
    $('#voice-box').classList.toggle('hidden', micMode === 'off');
    $('#rec-live-help').textContent = playback
      ? 'Now press play in your video player. Keep the video visible on screen so slides are caught. Press Stop when it ends.'
      : 'You can minimise this window. Recording keeps going in the background.';
    setMicButton();
    showPaused();
    $('#rec-quiet').classList.add('hidden');
    state.timer = setInterval(() => { $('#rec-timer').textContent = fmt(rec.elapsed()); pushState(); }, 400);
    if (!r.hasMeetingAudio) {
      toast('Computer sound could not be recorded on this system. Only the screen and your mic are recorded.', 7000);
    }
  } catch (e) {
    await rec.stop().catch(() => {});
    await api.abortRecording();
    let msg = e.message || String(e);
    if (/Permission|NotAllowed/i.test(msg)) {
      msg = 'Permission was refused. Allow Screen Recording (and System Audio Recording on Mac) for this app, then try again.';
    }
    toast(msg, 8000);
  }
}

async function stopRecording(makeNotes) {
  const rec = state.recorder;
  if (!rec) return;
  state.recorder = null;
  clearInterval(state.timer);
  const end = rec.elapsed();
  for (const sp of state.voiceSpans) if (sp.end === null) sp.end = end;
  const doubts = window.doubts.finish(end);
  await rec.stop();
  pushState();
  const { dir } = await api.stopRecording({ bookmarks: state.bookmarks, doubts, micUsed: Boolean(rec.micUsed), voiceSpans: state.voiceSpans, micMode: state.micMode, mode: state.recMode, later: !makeNotes, duration: end });
  $('#rec-live').classList.add('hidden');
  $('#rec-setup').classList.remove('hidden');
  if (makeNotes) runNotes([dir], $('#rec-title').value.trim());
  else toast('Recording saved. Make notes from it any time: My notes, Recordings, Make notes.', 8000);
  updateStart();
}

function addBookmark() {
  const rec = state.recorder;
  if (!rec) return;
  const label = $('#bookmark-label').value.trim() || 'Marked as important';
  const time = Math.max(0, rec.elapsed() - 5); // the moment usually started a little earlier
  state.bookmarks.push({ time, label });
  $('#bookmark-label').value = '';
  const li = document.createElement('li');
  li.textContent = `${fmt(time)}  ${label}`;
  $('#bookmark-list').appendChild(li);
  toast('Moment marked');
}

$('#rec-start').onclick = startRecording;
$('#rec-pause').onclick = () => setPaused(!state.recorder.paused);
$('#rec-stop').onclick = () => stopRecording(true);
$('#rec-stop-only').onclick = () => stopRecording(false);
$('#bookmark').onclick = addBookmark;
$('#mic-switch').addEventListener('change', (e) => setMic(e.target.checked));
api.onHotkey((k) => {
  if (!state.recorder) return;
  if (k === 'mic') { setMic(!state.recorder.micOn); toast(state.recorder.micOn ? 'Your voice is being captured' : 'Your voice is off', 1500); }
  if (k === 'mic-on') setMic(true);
  if (k === 'mic-off') setMic(false);
  if (k === 'bookmark') addBookmark();
  if (k === 'pause') setPaused(!state.recorder.paused);
  if (k === 'question') window.doubts.focus();
  if (k === 'stop') stopRecording(true);
});

// ------------------------------------------------------------ files tab
function renderFiles() {
  const ul = $('#file-list');
  ul.innerHTML = '';
  state.files.forEach((f, i) => {
    const li = document.createElement('li');
    li.innerHTML = `<span>${esc(f)}</span>`;
    const b = document.createElement('button');
    b.className = 'link';
    b.textContent = 'Remove';
    b.onclick = () => { state.files.splice(i, 1); renderFiles(); };
    li.appendChild(b);
    ul.appendChild(li);
  });
  $('#files-go').disabled = !(state.files.length || $('#url').value.trim());
}
function addFiles(paths) {
  for (const p of paths) if (p && !state.files.includes(p)) state.files.push(p);
  renderFiles();
}
const drop = $('#drop');
['dragenter', 'dragover'].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add('over'); }));
['dragleave', 'drop'].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove('over'); }));
drop.addEventListener('drop', (e) => addFiles(Array.from(e.dataTransfer.files).map((f) => api.pathOf(f))));
$('#pick').onclick = async () => addFiles(await api.pickFiles());
$('#url').addEventListener('input', renderFiles);
$('#files-go').onclick = () => {
  const inputs = [...state.files];
  const url = $('#url').value.trim();
  if (url) inputs.push(url);
  runNotes(inputs, $('#files-title').value.trim());
  // The files go with the job, so the list is ready for the next lecture.
  state.files = [];
  $('#url').value = '';
  $('#files-title').value = '';
  renderFiles();
};

// ------------------------------------------------------------ progress
function showProgress(open = true) {
  state.jobPercent = 0;
  if (open) $('#progress').classList.remove('hidden');
  $('#prog-title').textContent = 'Making your notes';
  $('#prog-bar').style.width = '0%';
  $('#prog-step').textContent = 'Starting';
  $('#prog-log').innerHTML = '';
  $('#prog-done').classList.add('hidden');
  $('#prog-cancel').classList.remove('hidden');
  $('#prog-hide').classList.remove('hidden');
  $('#prog-close').classList.add('hidden');
  $('#prog-retry').classList.add('hidden');
}
function logLine(text, cls) {
  const li = document.createElement('li');
  li.textContent = text;
  if (cls) li.className = cls;
  const log = $('#prog-log');
  log.appendChild(li);
  log.scrollTop = log.scrollHeight;
}
api.onEngine((ev) => {
  if (typeof ev.percent === 'number') {
    $('#prog-bar').style.width = `${Math.max(2, ev.percent)}%`;
    state.jobPercent = Math.round(ev.percent);
    updateJobChip();
  }
  if (ev.type === 'step') $('#prog-step').textContent = ev.message;
  else if (ev.type === 'warning') logLine(ev.message, 'warning');
  else if (ev.type === 'error') logLine(ev.message, 'error');
  else if (ev.type === 'info') logLine(ev.message);
});

// Notes are made one at a time. More jobs wait in a line and start by
// themselves, so a new recording can start while earlier notes are still made.
state.queue = [];
function runNotes(inputs, title) {
  if (!inputs.length) return;
  queueJob({ kind: 'make', inputs, title: title || '', slides: $('#rec-slides').checked, check: $('#rec-check').checked });
}
function queueJob(job) {
  state.queue.push(job);
  if (state.busy) toast(`Added to the line. ${plural(state.queue.length, 'job')} waiting. It starts by itself.`, 5000);
  updateJobChip();
  pumpQueue();
}
async function pumpQueue() {
  if (state.busy || !state.queue.length) return;
  const job = state.queue.shift();
  state.busy = true;
  state.job = job;
  renderFiles();
  // While recording, the progress window stays out of the way.
  showProgress(!state.recorder && !state.progressHidden);
  updateJobChip();
  let r;
  try {
    if (job.kind === 'remake') {
      $('#prog-title').textContent = 'Writing the notes again with your current settings';
      state.lastRun = null;
      r = await api.remake(job.folder);
    } else if (job.kind === 'course') {
      $('#prog-title').textContent = 'Making your course guide';
      state.lastRun = null;
      r = await api.makeCourse(job.folder);
    } else if (job.kind === 'slides') {
      $('#prog-title').textContent = 'Making your slides';
      state.lastRun = null;
      r = await api.makeSlides(job.folder);
    } else {
      state.lastRun = { inputs: job.inputs, title: job.title };
      r = await api.makeNotes(job.inputs, job.title, job.slides, job.check);
    }
  } catch (e) {
    r = { ok: false, error: e.message || String(e) };
  }
  r.kind = job.kind;
  finishRun(r);
  state.job = null;
  updateJobChip(r);
  if ($('#tab-library').classList.contains('active')) loadLibrary();
  pumpQueue();
}
function jobName(job) { return { slides: 'Slides', course: 'Course guide' }[job && job.kind] || 'Notes'; }
function updateJobChip(last) {
  const chip = $('#job-chip');
  if (state.busy) {
    const waiting = state.queue.length ? ` · ${state.queue.length} waiting` : '';
    chip.textContent = state.checking ? 'Check the slides' : `Making ${jobName(state.job).toLowerCase()} ${state.jobPercent || 0}%${waiting}`;
    chip.className = 'job-chip busy';
  } else if (last) {
    const what = jobName(last);
    chip.textContent = last.ok ? `${what} ready` : `${what} stopped`;
    chip.className = `job-chip ${last.ok ? 'ok' : 'bad'}`;
  } else {
    chip.className = 'job-chip hidden';
  }
}

function finishRun(r) {
  slideCheck.finish(false);
  state.busy = false;
  updateStart();
  if ($('#progress').classList.contains('hidden')) {
    const name = (r.result && r.result.title) || (state.job && state.job.title) || 'your lecture';
    const what = jobName(r);
    toast(r.ok ? `${what} ready: ${name}. Find them in My notes.` : `${what} for ${name} stopped: ${r.error}`, 9000);
  }
  renderFiles();
  $('#prog-cancel').classList.add('hidden');
  $('#prog-hide').classList.add('hidden');
  $('#prog-close').classList.remove('hidden');
  if (!r.ok) {
    $('#prog-title').textContent = r.error === 'Cancelled' ? 'Cancelled' : 'Something went wrong';
    $('#prog-step').textContent = r.code === 'NO_PYTHON'
      ? 'The notes engine is not set up yet. Run the setup script from the guide, then try again. Your recording is saved.'
      : r.error;
    // Anything that failed can be tried again with the same inputs in one press.
    $('#prog-retry').classList.toggle('hidden', r.error === 'Cancelled' || !state.lastRun);
    return;
  }
  const res = r.result;
  state.lastResult = res;
  $('#prog-bar').style.width = '100%';
  $('#prog-title').textContent = `Your ${jobName(r).toLowerCase()} ${r.kind === 'course' ? 'is' : 'are'} ready`;
  $('#prog-step').textContent = res.title;
  const parts = [];
  if (res.slides) parts.push(plural(res.slides, 'slide'));
  if (res.questions) parts.push(`${res.questions} questions from class`);
  if (res.doubts) parts.push(`${res.doubts_answered} of your ${plural(res.doubts, 'question')} answered`);
  if (res.duration) parts.push(`${fmt(res.duration)} of speech`);
  const who = res.ai_used && res.ai_used.length ? `Written by ${res.ai_used.join(' and ')}.` : 'No AI was used, so these are basic notes.';
  if (r.kind === 'slides') {
    const by = res.deckAi && res.deckAi.length ? `Planned by ${res.deckAi.join(' and ')}.` : 'No AI was used, so these are basic slides.';
    $('#prog-summary').textContent = `${plural(res.deckSlides, 'slide')}. ${by} Each click shows the next step, and the full explanation is in the speaker notes.`;
  } else if (r.kind === 'course') {
    const inIt = res.lectures.filter((l) => !l.problem).length;
    $('#prog-summary').textContent = `${plural(inIt, 'lecture')} together, with ${plural(res.questions, 'question')} in the mixed test. ${
      res.ai_used.length ? `Written by ${res.ai_used.join(' and ')}.` : 'No AI was used, so it holds the section summaries only.'}`;
  } else {
    $('#prog-summary').textContent = `${parts.join(', ')}. ${who}${res.deck ? ` ${plural(res.deckSlides, 'teaching slide')} made.` : ''}`;
  }
  const receipt = $('#receipt');
  receipt.replaceChildren(...(r.kind === 'slides' ? [] : receiptLines(res.receipt)).concat(r.kind === 'course' ? res.lectures.filter((l) => l.problem).map((l) => ({ text: `${l.title} is not in the guide. ${l.problem}`, bad: true })) : []).map((line) => {
    const li = document.createElement('li');
    li.textContent = line.text;
    if (line.bad) li.className = 'bad';
    return li;
  }));
  // A course guide is a short sheet already.
  for (const kind of ['summary', 'cheatsheet']) $(`#dl-${kind}`).classList.toggle('hidden', r.kind === 'course');
  $('#dl-phone').classList.toggle('hidden', !res.phonePath);
  $('#dl-srt').classList.toggle('hidden', !res.srtPath);
  $('#dl-quiz').classList.toggle('hidden', !res.quiz);
  $('#dl-deck').classList.toggle('hidden', !res.deck);
  $('#open-deck').classList.toggle('hidden', !res.deck);
  $('#open-html').classList.toggle('hidden', !res.html);
  $('#prog-done').classList.remove('hidden');
  $('#dl-cards').classList.toggle('hidden', !res.flashcardsPath);
  $('#dl-pdf').classList.toggle('hidden', !res.pdf);
  renderFiles();
}
$('#prog-cancel').onclick = () => api.cancelNotes();
$('#prog-retry').onclick = () => { if (state.lastRun) runNotes(state.lastRun.inputs, state.lastRun.title); };
$('#prog-close').onclick = () => $('#progress').classList.add('hidden');
$('#prog-hide').onclick = () => { state.progressHidden = true; $('#progress').classList.add('hidden'); };
$('#job-chip').onclick = () => { state.progressHidden = false; $('#progress').classList.remove('hidden'); };
$('#dl-pdf').onclick = () => state.lastResult && api.saveAs(state.lastResult.pdf, `${(state.lastResult.title || 'notes').replace(/[\\/:*?"<>|]+/g, '')}.pdf`);
for (const kind of ['summary', 'cheatsheet']) {
  $(`#dl-${kind}`).onclick = (e) => state.lastResult && downloadSheet(state.lastResult.outDir, state.lastResult.title, kind, e.currentTarget);
}
$('#open-html').onclick = () => state.lastResult && api.openNotes(state.lastResult.outDir);
$('#dl-phone').onclick = () => state.lastResult && savePhonePack(state.lastResult.phonePath, state.lastResult.title);
$('#dl-srt').onclick = () => state.lastResult && api.saveAs(state.lastResult.srtPath, `${fileTitle(state.lastResult.title)}.srt`);
$('#dl-quiz').onclick = () => state.lastResult && openQuizFile({ folder: state.lastResult.outDir, title: state.lastResult.title });
$('#dl-cards').onclick = () => state.lastResult && api.saveAs(state.lastResult.flashcardsPath, 'flashcards.txt');
$('#open-folder').onclick = () => state.lastResult && api.show(state.lastResult.pdf || state.lastResult.html || state.lastResult.deck);
$('#dl-deck').onclick = () => state.lastResult && api.saveAs(state.lastResult.deck, deckName(state.lastResult.title));
$('#open-deck').onclick = () => state.lastResult && openDeck(state.lastResult.deck);

function fileTitle(title) { return (title || 'notes').replace(/[\\/:*?"<>|]+/g, ''); }
async function savePhonePack(file, title) {
  const r = await api.saveAs(file, `${fileTitle(title)} - phone pack.html`);
  if (r.ok) toast('Saved. Send this file to your phone, for example by email or Google Drive, and open it there in the browser.', 9000);
}

// ------------------------------------------------------------ summary and cheatsheet
const SHEET_NAMES = { summary: 'Summary', cheatsheet: 'Cheatsheet' };
const sheetsRunning = new Set();
async function downloadSheet(folder, title, kind, button) {
  const name = SHEET_NAMES[kind];
  if (state.job && state.job.kind === 'remake' && state.job.folder === folder) {
    toast(`These notes are being written again. Make the ${kind} when they are ready.`, 6000);
    return;
  }
  const key = `${kind}:${folder}`;
  if (sheetsRunning.has(key)) { toast(`The ${kind} is still being made.`); return; }
  sheetsRunning.add(key);
  const label = button.textContent;
  button.disabled = true;
  button.textContent = `Making ${kind}…`;
  // A sheet made earlier opens at once, so only a real wait is announced.
  const wait = setTimeout(() => toast(`Making the ${kind}. This can take a few minutes. You can keep using the app.`, 7000), 800);
  const r = await api.sheet(folder, kind).catch((e) => ({ ok: false, error: e.message }));
  clearTimeout(wait);
  sheetsRunning.delete(key);
  button.disabled = false;
  button.textContent = label;
  if (!r.ok) { toast(`${name}: ${r.error}`, 9000); return; }
  api.saveAs(r.pdf, `${(title || 'notes').replace(/[\\/:*?"<>|]+/g, '')} - ${name}.pdf`);
}

// ------------------------------------------------------------ library
async function loadLibrary() {
  const box = $('#library');
  const items = await api.library($('#lib-search').value);
  loadCourses();
  loadRecordings();
  if (!items.length) {
    box.innerHTML = '<p class="muted">No notes yet. Record a class or add files to make your first notes.</p><button class="ghost" id="lib-sample">See sample notes</button>';
    $('#lib-sample').onclick = () => api.openSample();
    return;
  }
  box.innerHTML = '';
  for (const it of items) {
    const card = document.createElement('div');
    card.className = 'note-card';
    const meta = [new Date(it.created).toLocaleString(), it.slides ? plural(it.slides, 'slide') : '', it.questions ? plural(it.questions, 'question') : '',
      it.receipt && it.receipt.recorded >= 60 ? `covers ${Math.round(it.receipt.covered / 60)} of ${Math.round(it.receipt.recorded / 60)} min` : '']
      .filter(Boolean).join(' · ');
    card.innerHTML = `<div class="info"><h4>${esc(it.title || it.name)}</h4><div class="muted small">${esc(meta)}</div></div><div class="actions"></div>`;
    const actions = card.querySelector('.actions');
    const btn = (label, fn, cls = 'ghost') => { const b = document.createElement('button'); b.className = cls; b.textContent = label; b.onclick = fn; actions.appendChild(b); };
    btn('Download PDF', async () => {
      let pdf = it.pdf;
      if (!pdf) pdf = await api.pdfAgain(it.folder);
      if (!pdf) { toast('The PDF could not be made. Press Open, then Open in browser, and print the notes from there.', 7000); return; }
      api.saveAs(pdf, `${(it.title || 'notes').replace(/[\\/:*?"<>|]+/g, '')}.pdf`);
    }, 'primary');
    btn('Summary', (e) => downloadSheet(it.folder, it.title, 'summary', e.currentTarget));
    btn('Cheatsheet', (e) => downloadSheet(it.folder, it.title, 'cheatsheet', e.currentTarget));
    btn('Open', () => api.openNotes(it.folder));
    if (it.phone) btn('Phone pack', () => savePhonePack(it.phone, it.title));
    if (it.deck) {
      btn('Open slides', () => openDeck(it.deck));
      btn('Download slides', () => api.saveAs(it.deck, deckName(it.title)));
    } else btn('Make slides', () => makeSlides(it));
    btn('Ask', () => openAsk(it));
    if (it.flashcards) btn('Flashcards', () => api.saveAs(it.flashcards, 'flashcards.txt'));
    if (it.quiz) btn('Quiz file', () => openQuizFile(it));
    if (it.srt) btn('Subtitles', () => api.saveAs(it.srt, `${fileTitle(it.title)}.srt`));
    btn('Markdown', () => api.saveAs(it.markdown, 'notes.md'));
    btn('Remake', () => remake(it.folder), 'link');
    if (it.deck) btn('Make slides again', () => makeSlides(it), 'link');
    btn('Folder', () => api.show(it.html), 'link');
    btn('Remove', () => removeItem(it.folder, 'these notes'), 'link danger-link');
    box.appendChild(card);
  }
}

async function removeItem(folder, what) {
  const r = await api.removeItem(folder, what);
  if (r.ok) { toast('Moved to the Trash. You can bring it back from there.', 6000); loadLibrary(); }
  else if (r.error) toast(r.error, 7000);
}

async function loadRecordings() {
  const box = $('#recordings');
  const recs = await api.recordings();
  if (!recs.length) { box.innerHTML = '<p class="muted">No recordings yet.</p>'; return; }
  box.innerHTML = '';
  for (const r of recs) {
    const card = document.createElement('div');
    card.className = 'note-card';
    const when = r.started ? new Date(r.started).toLocaleString() : '';
    const meta = [when, r.duration ? fmt(r.duration) : '', `${r.sizeMb} MB`].filter(Boolean).join(' · ');
    const queued = state.queue.some((j) => j.inputs && j.inputs.includes(r.folder)) || (state.job && state.job.inputs && state.job.inputs.includes(r.folder));
    const tag = queued ? '<span class="tag">notes on the way</span>'
      : r.notesMade ? '<span class="tag ok">notes made</span>' : r.notesLater ? '<span class="tag">no notes yet</span>' : '';
    card.innerHTML = `<div class="info"><h4>${esc(r.title)}${r.unfinished ? '<span class="tag">stopped early</span>' : ''}${tag}</h4>` +
      `<div class="muted small">${esc(meta)}</div></div><div class="actions"></div>`;
    const actions = card.querySelector('.actions');
    const b1 = document.createElement('button');
    b1.className = r.notesMade ? 'ghost' : 'primary'; b1.textContent = r.notesMade ? 'Make notes again' : 'Make notes';
    b1.disabled = queued;
    b1.onclick = () => { runNotes([r.folder], r.title); setTimeout(loadRecordings, 300); };
    const b2 = document.createElement('button');
    b2.className = 'link'; b2.textContent = 'Folder';
    b2.onclick = () => api.show(r.folder);
    const b3 = document.createElement('button');
    b3.className = 'link danger-link'; b3.textContent = 'Remove';
    b3.disabled = queued;
    b3.onclick = () => removeItem(r.folder, 'this recording');
    actions.append(b1, b2, b3);
    box.appendChild(card);
  }
}

function deckName(title) { return `${(title || 'slides').replace(/[\\/:*?"<>|]+/g, '')} slides.pptx`; }
async function openDeck(file) {
  const err = await api.open(file);
  if (err) toast('No program on this computer opens PowerPoint files. PowerPoint, Keynote, Google Slides and the free LibreOffice all can.', 9000);
}
function makeSlides(it) {
  const same = (j) => j && j.kind === 'slides' && j.folder === it.folder;
  if (same(state.job) || state.queue.some(same)) { toast('These slides are already on the way.'); return; }
  queueJob({ kind: 'slides', folder: it.folder, title: it.title || it.name });
}

function remake(folder) {
  queueJob({ kind: 'remake', folder });
}

// The quiz as a file for Moodle, Canvas or a spreadsheet.
let quizFor = null;
function openQuizFile(it) { quizFor = it; $('#quiz-sheet').classList.remove('hidden'); }
$('#quiz-close').onclick = () => $('#quiz-sheet').classList.add('hidden');
$$('[data-quiz]').forEach((b) => { b.onclick = async () => {
  b.disabled = true;
  const r = await api.quizFile(quizFor.folder, b.dataset.quiz);
  b.disabled = false;
  if (!r.ok) { toast(r.error, 7000); return; }
  const saved = await api.saveAs(r.file, `${fileTitle(quizFor.title)} - ${r.file.split(/[\\/]/).pop()}`);
  if (saved.ok) $('#quiz-sheet').classList.add('hidden');
}; });

let askFolder = null;
function openAsk(it) {
  askFolder = it.folder;
  $('#ask-title').textContent = it.title || it.name;
  $('#ask-answer').textContent = '';
  $('#ask-sheet').classList.remove('hidden');
  $('#ask-q').focus();
}
$('#ask-close').onclick = () => $('#ask-sheet').classList.add('hidden');
$('#ask-go').onclick = async () => {
  const q = $('#ask-q').value.trim();
  if (!q || !askFolder) return;
  $('#ask-go').disabled = true;
  $('#ask-answer').textContent = 'Thinking…';
  const r = await api.ask(askFolder, q);
  $('#ask-go').disabled = false;
  $('#ask-answer').textContent = r.type === 'answer'
    ? r.markdown + '\n\n(Saved in questions_and_answers.md in the notes folder.)'
    : r.message || 'No answer';
};
let searchTimer;
$('#lib-search').addEventListener('input', () => { clearTimeout(searchTimer); searchTimer = setTimeout(loadLibrary, 250); });

// ------------------------------------------------------------ settings
// Every language the speech model knows, by its short code. The names come from the browser.
const SPOKEN = ('af am ar as az ba be bg bn bo br bs ca cs cy da de el en es et eu fa fi fo fr gl gu ha haw he hi hr ht hu hy id is it ja jw ka kk km kn '
  + 'ko la lb ln lo lt lv mg mi mk ml mn mr ms mt my ne nl nn no oc pa pl ps pt ro ru sa sd si sk sl sn so sq sr su sv sw ta te tg th tk tl tr tt uk ur uz vi yi yo yue zh').split(' ');
function fillSpoken(current) {
  const names = new Intl.DisplayNames(['en'], { type: 'language' });
  const name = (c) => { try { return names.of(c === 'jw' ? 'jv' : c); } catch (_) { return c; } };
  const list = [...new Set([...SPOKEN, current].filter((c) => c && c !== 'hinglish'))].map((c) => [c, name(c)]).sort((a, b) => a[1].localeCompare(b[1]));
  $('#s-spokenLanguage').innerHTML = [['', 'Find out by itself'], ['hinglish', 'Hindi + English mixed class (trial)'], ...list]
    .map(([c, n]) => `<option value="${esc(c)}">${esc(n)}</option>`).join('');
}
const FIELDS = ['backend', 'depth', 'notesLanguage', 'spokenLanguage', 'whisperModel', 'customInstructions', 'outputDir', 'pythonPath'];
async function loadSettings() {
  const s = await api.getSettings();
  fillSpoken(s.spokenLanguage);
  for (const f of FIELDS) { const el = $(`#s-${f}`); if (el) el.value = s[f] || ''; }
  $('#s-localOnly').checked = Boolean(s.localOnly);
  $('#s-includeTranscript').checked = Boolean(s.includeTranscript);
  $('#s-boardCapture').checked = s.boardCapture !== false;
  $$('.want-slides').forEach((c) => { c.checked = Boolean(s.makeSlides); });
  $$('.want-check').forEach((c) => { c.checked = Boolean(s.checkSlides); });
  $('#s-geminiKey').placeholder = s.hasGeminiKey ? 'Saved. Type a new key to replace it.' : 'AIza…';
  $('#s-apiKey').placeholder = s.hasApiKey ? 'Saved. Type a new key to replace, or clear and save to remove.' : 'sk-ant-…';
  const micRadio = document.querySelector(`input[name=mic][value="${s.micMode || 'auto'}"]`);
  if (micRadio) micRadio.checked = true;
}
// The lock works at once, without Save, also for notes that are being made now.
$('#s-localOnly').addEventListener('change', async (e) => {
  await api.setSettings({ localOnly: e.target.checked });
  toast(e.target.checked ? 'From now on nothing is sent to an AI on the internet.' : 'AI on the internet can be used again.', 5000);
  await renderAiCards();
  refreshBadge();
});
// A ready message for the meeting chat. It says where the lecture goes with the settings of this moment.
$('#consent-copy').onclick = async () => {
  await navigator.clipboard.writeText(consentMessage(await api.getSettings()));
  toast('Copied. Paste it in the meeting chat before you start.', 5000);
};
$('#s-save').onclick = async () => {
  const patch = {};
  for (const f of FIELDS) { const el = $(`#s-${f}`); if (el) patch[f] = el.value.trim(); }
  if (!patch.notesLanguage) patch.notesLanguage = 'English';
  patch.includeTranscript = $('#s-includeTranscript').checked;
  patch.boardCapture = $('#s-boardCapture').checked;
  const key = $('#s-apiKey').value;
  if (key) patch.apiKey = key;
  const gkey = $('#s-geminiKey').value;
  if (gkey) patch.geminiKey = gkey;
  await api.setSettings(patch);
  $('#s-apiKey').value = '';
  $('#s-geminiKey').value = '';
  renderAiCards();
  $('#s-saved').textContent = 'Saved';
  setTimeout(() => { $('#s-saved').textContent = ''; }, 2000);
  loadSettings();
  refreshBadge();
};
$('#pick-out').onclick = async () => { const d = await api.pickFolder(); if (d) $('#s-outputDir').value = d; };
$('#pick-py').onclick = async () => { const p = await api.pickPython(); if (p) $('#s-pythonPath').value = p; };
$('#s-check').onclick = async () => {
  const box = $('#doctor');
  box.classList.remove('hidden');
  box.textContent = 'Checking…';
  const r = await refreshBadge();
  if (!r.ok) { box.textContent = r.error; return; }
  const rep = r.report;
  const lines = [
    `Notes engine        ready (version ${rep.version})`,
    `Video and sound     ${String(rep.ffmpeg).startsWith('missing') ? rep.ffmpeg : 'ready'}`,
    `Speech to text      ${rep.speech_to_text}`,
    `Slide text reading  ${rep.ocr}`,
    `PowerPoint pictures ${String(rep.libreoffice).includes('not installed') ? rep.libreoffice : 'ready'}`,
    `Web video links     ${String(rep.yt_dlp).includes('not installed') ? rep.yt_dlp : 'ready'}`,
    '',
    ...Object.values(rep.ai).map((a) => `${a.ready ? 'READY ' : 'no    '} ${a.label}: ${a.detail}`),
  ];
  box.textContent = lines.join('\n');
};
// The same choice on both screens. It is remembered for next time.
for (const [box, setting] of [['.want-slides', 'makeSlides'], ['.want-check', 'checkSlides']]) {
  $$(box).forEach((c) => c.addEventListener('change', () => {
    $$(box).forEach((o) => { o.checked = c.checked; });
    api.setSettings({ [setting]: c.checked });
  }));
}
document.querySelectorAll('input[name=mic]').forEach((r) => r.addEventListener('change', () => api.setSettings({ micMode: r.value })));

// ------------------------------------------------------------ start
(async function init() {
  state.info = await api.info();
  window.__platform = state.info.platform;
  const mod = state.info.platform === 'darwin' ? 'Cmd' : 'Ctrl';
  $$('.hk-mic').forEach((k) => { k.textContent = `${mod}+Shift+M`; });
  $$('.hk-bm').forEach((k) => { k.textContent = `${mod}+Shift+B`; });
  $$('.hk-ask').forEach((k) => { k.textContent = `${mod}+Shift+D`; });
  await loadSettings();
  loadSources();
  refreshBadge();
  renderFiles();
  const s = await api.getSettings();
  if (!s.welcomed && !state.info.smoke) showWelcome();
  else if (!s.toured && !state.info.smoke && window.startTour) window.startTour();
})();
