// Courses in My notes: lectures of one subject, with one guide, formula sheet and mixed test.
/* global api, $, state, esc, plural, toast, queueJob, savePhonePack, openAsk, openQuizFile, removeItem, fileTitle */
let courseFolder = null; // the course being changed, or null for a new one

async function openCourse(course = null) {
  const notes = await api.library('');
  if (!notes.length) { toast('Make some notes first. Then put them together in a course.', 5000); return; }
  courseFolder = course && course.folder;
  const has = new Set(course ? course.lectures.map((l) => l.name) : []);
  $('#course-title').textContent = course ? 'Edit course' : 'New course';
  $('#course-name').value = course ? course.title : '';
  $('#course-lectures').innerHTML = notes.map((n) => `<label class="check"><input type="checkbox" value="${esc(n.name)}" ${has.has(n.name) ? 'checked' : ''}>
    <span>${esc(n.title || n.name)} <span class="muted small">${esc(new Date(n.created).toLocaleDateString())}</span></span></label>`).join('');
  $('#course-sheet').classList.remove('hidden');
  $('#course-name').focus();
}
$('#course-new').onclick = () => openCourse();
$('#course-close').onclick = () => $('#course-sheet').classList.add('hidden');
$('#course-save').onclick = async () => {
  const lectures = [...document.querySelectorAll('#course-lectures input:checked')].map((b) => b.value);
  const r = await api.saveCourse({ folder: courseFolder, name: $('#course-name').value, lectures });
  if (!r.ok) { toast(r.error, 5000); return; }
  $('#course-sheet').classList.add('hidden');
  loadCourses();
};

function makeCourse(c) {
  const same = (j) => j && j.kind === 'course' && j.folder === c.folder;
  if (same(state.job) || state.queue.some(same)) { toast('This guide is already on the way.'); return; }
  queueJob({ kind: 'course', folder: c.folder, title: c.title });
}

async function loadCourses() {
  const list = await api.courses();
  $('#courses').replaceChildren(...list.map((c) => {
    const card = document.createElement('div');
    card.className = 'note-card';
    const lines = [plural(c.lectures.length, 'lecture')];
    if (c.stale) lines.push('changed since the guide was made');
    if (c.missing.length) lines.push(`not in the guide: ${c.missing.join(', ')}`);
    card.innerHTML = `<div class="info"><h4>${esc(c.title)}</h4><div class="muted small">${esc(lines.join(' · '))}</div></div><div class="actions"></div>`;
    const btn = (label, fn, cls = 'ghost') => {
      const b = document.createElement('button');
      b.className = cls; b.textContent = label; b.onclick = fn;
      card.querySelector('.actions').appendChild(b);
    };
    if (!c.made || c.stale) btn(c.made ? 'Make guide again' : 'Make guide', () => makeCourse(c), 'primary');
    if (c.made) {
      btn('Download PDF', async () => {
        const pdf = c.pdf || await api.pdfAgain(c.folder);
        if (pdf) api.saveAs(pdf, `${fileTitle(c.title)} - revision guide.pdf`);
        else toast('The PDF could not be made. Press Open, then Open in browser, and print it from there.', 7000);
      }, c.stale ? 'ghost' : 'primary');
      btn('Open', () => api.openNotes(c.folder));
      if (c.phone) btn('Phone pack', () => savePhonePack(c.phone, c.title));
      if (c.flashcards) btn('Flashcards', () => api.saveAs(c.flashcards, 'flashcards.txt'));
      if (c.quiz) btn('Quiz file', () => openQuizFile(c));
      btn('Ask', () => openAsk(c));
      if (!c.stale) btn('Make guide again', () => makeCourse(c), 'link');
    }
    btn('Edit', () => openCourse(c), 'link');
    btn('Remove', () => removeItem(c.folder, 'this course'), 'link danger-link');
    return card;
  }));
}
