/* global api, state, $, fmt, toast, pushState */
// Questions the user types while recording. Each one keeps the time typing began,
// so the notes can tie it to what was being taught. The list is saved to the
// recording folder on every change, so a crash does not lose a question.
(function () {
  const box = $('#doubt-text');
  let startedAt = null; // when typing began in the box
  let barDraft = null; // text still being typed in the floating bar

  function save() {
    api.saveDoubts(state.doubts).then((ok) => {
      if (!ok) toast('Your question could not be saved to the disk yet. It is saved again when you press Stop.', 7000);
    });
    pushState();
  }

  function render() {
    const list = $('#doubt-list');
    list.innerHTML = '';
    for (const d of state.doubts) {
      const li = document.createElement('li');
      const when = document.createElement('span');
      when.className = 'doubt-time';
      when.textContent = fmt(d.time);
      const text = document.createElement('textarea');
      text.rows = 1;
      text.value = d.text;
      text.setAttribute('aria-label', `Question typed at ${fmt(d.time)}`);
      text.addEventListener('input', () => { d.text = text.value; });
      text.addEventListener('change', () => { if (text.value.trim()) save(); else remove(d); });
      const del = document.createElement('button');
      del.className = 'link';
      del.textContent = 'Remove';
      del.onclick = () => remove(d);
      li.append(when, text, del);
      list.appendChild(li);
    }
    $('#doubt-count').textContent = state.doubts.length ? `(${state.doubts.length})` : '';
  }

  function remove(d) {
    if (!state.doubts.includes(d)) return;
    state.doubts = state.doubts.filter((x) => x !== d);
    render();
    save();
  }

  function add(text, time) {
    const clean = String(text || '').replace(/\s+/g, ' ').trim();
    if (!clean) return false;
    state.doubts.push({ time: Math.max(0, Number(time) || 0), text: clean });
    state.doubts.sort((a, b) => a.time - b.time);
    render();
    save();
    return true;
  }

  function addFromBox() {
    const added = add(box.value, startedAt === null && state.recorder ? state.recorder.elapsed() : startedAt);
    box.value = '';
    startedAt = null;
    return added;
  }

  box.addEventListener('input', () => {
    if (!box.value.trim()) startedAt = null;
    else if (startedAt === null && state.recorder) startedAt = state.recorder.elapsed();
  });
  box.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter' || e.isComposing) return;
    e.preventDefault();
    if (addFromBox()) toast('Question added. It will be answered in your notes.', 2000);
  });
  $('#doubt-add').onclick = () => {
    if (addFromBox()) toast('Question added. It will be answered in your notes.', 2000);
    box.focus();
  };

  // The floating bar sends each question here, and what is still being typed there.
  api.onBarQuestion((q) => {
    if (!state.recorder) return;
    if (q.draft) { barDraft = q; return; }
    barDraft = null;
    add(q.text, q.time);
  });

  window.doubts = {
    reset() { state.doubts = []; box.value = ''; startedAt = null; barDraft = null; render(); },
    // Called on Stop: a question that was typed but not added yet still counts.
    finish(end) {
      if (box.value.trim()) add(box.value, startedAt === null ? end : startedAt);
      if (barDraft) add(barDraft.text, barDraft.time);
      box.value = '';
      startedAt = null;
      barDraft = null;
      return state.doubts.filter((d) => d.text.trim());
    },
    focus() { box.scrollIntoView({ block: 'center' }); box.focus(); },
  };
})();
