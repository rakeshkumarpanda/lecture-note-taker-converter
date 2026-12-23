// Where recordings and notes live on disk, and the list shown in the Library.
const fs = require('fs');
const path = require('path');

function stamp(d = new Date()) {
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}_${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}`;
}

function safeName(s) {
  return String(s || '').replace(/[^\w\- ]+/g, '').trim().replace(/\s+/g, '_').slice(0, 50);
}

class Store {
  constructor(getRoot) {
    this.getRoot = getRoot;
    this.rec = null; // the recording in progress
  }

  get root() { return this.getRoot(); }

  newFolder(kind, title) {
    const name = stamp() + (title ? `_${safeName(title)}` : '');
    const dir = path.join(this.root, kind, name);
    fs.mkdirSync(dir, { recursive: true });
    return dir;
  }

  startRecording(title, kinds) {
    if (this.rec) throw new Error('A recording is already running.');
    const dir = this.newFolder('recordings', title);
    const files = {};
    const streams = {};
    for (const k of kinds) {
      files[k] = `${k}.webm`;
      streams[k] = fs.createWriteStream(path.join(dir, files[k]));
      // A full disk or a removed drive must not crash the app. The error is kept
      // and shown, and what was written so far stays usable.
      streams[k].on('error', (e) => { if (this.rec) this.rec.error = this.rec.error || e.message; });
    }
    this.rec = { dir, title, files, streams, started: Date.now(), error: null };
    // Written now, so a crash or power cut still leaves a folder the engine can read.
    fs.writeFileSync(path.join(dir, 'session.json'), JSON.stringify({
      title: title || '', started: new Date().toISOString(), files, bookmarks: [], unfinished: true,
    }, null, 2));
    return dir;
  }

  writeChunk(kind, buf) {
    const r = this.rec;
    if (!r || !r.streams[kind] || r.error) return false;
    try {
      r.streams[kind].write(Buffer.from(buf));
    } catch (e) {
      r.error = r.error || e.message;
      return false;
    }
    return true;
  }

  // Questions typed during the recording, written at once so a crash keeps them.
  saveDoubts(list) {
    const r = this.rec;
    if (!r) return false;
    r.doubts = (Array.isArray(list) ? list : [])
      .map((d) => ({ time: Math.max(0, Number(d && d.time) || 0), text: String((d && d.text) || '').trim() }))
      .filter((d) => d.text);
    const f = path.join(r.dir, 'session.json');
    try {
      const session = { ...JSON.parse(fs.readFileSync(f, 'utf8')), doubts: r.doubts };
      // Written beside the old file and swapped in, so the file is never half written.
      fs.writeFileSync(`${f}.tmp`, JSON.stringify(session, null, 2));
      fs.renameSync(`${f}.tmp`, f);
      return true;
    } catch (_) { return false; }
  }

  async stopRecording({ bookmarks = [], doubts = null, micUsed = false, notes = '', voiceSpans = [], micMode = 'hotkey', mode = 'meeting', later = false, duration = null } = {}) {
    const r = this.rec;
    if (!r) throw new Error('No recording is running.');
    // A stream that hit an error may never report that it closed, so stop waiting after 10 s.
    await Promise.all(Object.values(r.streams).map((s) => new Promise((res) => {
      const t = setTimeout(res, 10000);
      try { s.end(() => { clearTimeout(t); res(); }); } catch (_) { clearTimeout(t); res(); }
    })));
    const files = {};
    for (const [k, f] of Object.entries(r.files)) {
      const full = path.join(r.dir, f);
      if (fs.existsSync(full) && fs.statSync(full).size > 0) files[k] = f;
      else fs.rmSync(full, { force: true });
    }
    if (!micUsed && files.mic) {
      fs.rmSync(path.join(r.dir, files.mic), { force: true });
      delete files.mic;
    }
    const session = {
      title: r.title || '',
      started: new Date(r.started).toISOString(),
      // The recorder's own time leaves out pauses.
      duration: Number.isFinite(duration) ? duration : (Date.now() - r.started) / 1000,
      files,
      bookmarks,
      doubts: doubts || r.doubts || [],
      voiceSpans,
      micMode,
      mode,
      userNotes: notes,
      notesLater: Boolean(later),
    };
    fs.writeFileSync(path.join(r.dir, 'session.json'), JSON.stringify(session, null, 2));
    this.rec = null;
    return { dir: r.dir, session };
  }

  abortRecording() {
    if (!this.rec) return;
    for (const s of Object.values(this.rec.streams)) s.end();
    this.rec = null;
  }

  library() {
    const dir = path.join(this.root, 'notes');
    if (!fs.existsSync(dir)) return [];
    const items = [];
    for (const name of fs.readdirSync(dir)) {
      const folder = path.join(dir, name);
      const metaFile = path.join(folder, 'meta.json');
      if (!fs.existsSync(metaFile)) continue;
      try {
        const meta = JSON.parse(fs.readFileSync(metaFile, 'utf8'));
        const pdf = path.join(folder, 'notes.pdf');
        const deck = path.join(folder, 'slides.pptx');
        items.push({
          folder,
          name,
          title: meta.title,
          created: fs.statSync(metaFile).mtimeMs,
          pdf: fs.existsSync(pdf) ? pdf : null,
          deck: fs.existsSync(deck) ? deck : null,
          html: path.join(folder, meta.html || 'notes.html'),
          markdown: path.join(folder, 'notes.md'),
          flashcards: meta.flashcards ? path.join(folder, meta.flashcards) : null,
          aiUsed: meta.ai_used || [],
          slides: meta.slides,
          questions: meta.questions,
          duration: meta.duration,
          receipt: meta.receipt || null,
          phone: meta.phone ? path.join(folder, meta.phone) : null,
          quiz: Boolean(meta.study && fs.existsSync(path.join(folder, meta.study))),
          srt: (meta.subtitles || []).includes('transcript.srt') ? path.join(folder, 'transcript.srt') : null,
        });
      } catch (_) { /* skip broken folders */ }
    }
    return items.sort((a, b) => b.created - a.created);
  }

  // A course is a named list of lectures. Its guide is written in its own folder.
  saveCourse({ folder = null, name, lectures }) {
    const title = String(name || '').trim();
    const known = new Set(this.library().map((n) => n.name));
    const list = (lectures || []).filter((l) => known.has(l));
    if (!title) throw new Error('Give the course a name.');
    if (!list.length) throw new Error('Choose at least one lecture.');
    const dir = folder ? path.join(this.root, 'courses', path.basename(folder)) : this.newFolder('courses', title);
    // Folder names begin with the date and time, so this puts the lectures in the order they were made.
    fs.writeFileSync(path.join(dir, 'course.json'), JSON.stringify({ name: title, lectures: list.sort() }, null, 2));
    return dir;
  }

  courses() {
    const dir = path.join(this.root, 'courses');
    if (!fs.existsSync(dir)) return [];
    const notes = new Map(this.library().map((n) => [n.name, n]));
    const out = [];
    for (const id of fs.readdirSync(dir)) {
      const folder = path.join(dir, id);
      const at = (f) => (f && fs.existsSync(path.join(folder, f)) ? path.join(folder, f) : null);
      try {
        const course = JSON.parse(fs.readFileSync(path.join(folder, 'course.json'), 'utf8'));
        const lectures = course.lectures.map((n) => notes.get(n)).filter(Boolean);
        const made = at('meta.json') ? fs.statSync(path.join(folder, 'meta.json')).mtimeMs : 0;
        const meta = made ? JSON.parse(fs.readFileSync(path.join(folder, 'meta.json'), 'utf8')) : {};
        out.push({ folder, title: course.name, made: Boolean(made), pdf: at('notes.pdf'), phone: at(meta.phone),
          flashcards: at(meta.flashcards), quiz: Boolean(at(meta.study)),
          lectures: lectures.map((n) => ({ name: n.name, title: n.title, folder: n.folder })),
          missing: made ? (meta.lectures || []).filter((l) => l.problem).map((l) => l.title) : [],
          // A lecture was added, or written again, after the guide was made.
          stale: Boolean(made) && [fs.statSync(path.join(folder, 'course.json')).mtimeMs, ...lectures.map((n) => n.created)].some((t) => t > made) });
      } catch (_) { /* skip broken folders */ }
    }
    return out.sort((a, b) => a.title.localeCompare(b.title));
  }

  // The summary or cheatsheet PDF, if it was made after the notes were last written.
  // After a Remake the old one no longer matches, so it counts as not made.
  sheetPdf(folder, kind) {
    const pdf = path.join(folder, `${kind}.pdf`);
    try {
      return fs.statSync(pdf).mtimeMs >= fs.statSync(path.join(folder, 'notes.md')).mtimeMs ? pdf : null;
    } catch (_) { return null; }
  }

  // Only folders the app made, and not the recording that is running now.
  removable(folder) {
    const real = path.resolve(String(folder || ''));
    const inside = ['notes', 'recordings', 'courses'].some((k) => {
      const base = path.resolve(this.root, k) + path.sep;
      return real.startsWith(base) && real.length > base.length && !real.slice(base.length).includes(path.sep);
    });
    if (!inside || !fs.existsSync(real)) return { ok: false, reason: 'This folder was not made by the app, so it is not removed.' };
    if (this.rec && path.resolve(this.rec.dir) === real) return { ok: false, reason: 'This recording is still running. Stop it first.' };
    let title = path.basename(real);
    for (const f of ['course.json', 'meta.json', 'session.json']) {
      try { const d = JSON.parse(fs.readFileSync(path.join(real, f), 'utf8')); title = d.title || d.name || title; break; } catch (_) { /* next */ }
    }
    return { ok: true, title };
  }

  isRecording(input) {
    return fs.existsSync(path.join(String(input || ''), 'session.json'));
  }

  // What a set of notes is made from. Two jobs with the same key read the same things.
  jobKey(inputs, title, choices) {
    const files = inputs.map((i) => {
      try {
        // A recording's own details file changes when its notes are made, so its sound and picture count.
        const list = this.isRecording(i) ? fs.readdirSync(i).filter((f) => f.endsWith('.webm')).sort().map((f) => path.join(i, f)) : [i];
        return [i, ...list.map((f) => { const s = fs.statSync(f); return `${path.basename(f)}:${s.size}:${Math.floor(s.mtimeMs)}`; })];
      } catch (_) { return [i]; }
    });
    return JSON.stringify([files, title || '', choices || []]);
  }

  startJob(folder, key) { fs.writeFileSync(path.join(folder, 'job.json'), JSON.stringify({ key })); }

  // A folder where the same notes were started, the inputs were read in full, and the
  // run then stopped. Making the notes again goes on from there.
  unfinishedJob(key) {
    const dir = path.join(this.root, 'notes');
    if (!fs.existsSync(dir)) return null;
    for (const name of fs.readdirSync(dir).sort().reverse()) {
      const folder = path.join(dir, name);
      try {
        if (fs.existsSync(path.join(folder, 'meta.json'))) continue;
        if (JSON.parse(fs.readFileSync(path.join(folder, 'job.json'), 'utf8')).key !== key) continue;
        const m = JSON.parse(fs.readFileSync(path.join(folder, 'material.json'), 'utf8'));
        if (!m.warnings.length) return folder;
      } catch (_) { /* not started by this version, or stopped before the inputs were read */ }
    }
    return null;
  }

  // Slide pictures seen in a video, for the check before the notes are written.
  seenSlides(folder) {
    try {
      const m = JSON.parse(fs.readFileSync(path.join(folder, 'material.json'), 'utf8'));
      return m.slides.filter((s) => s.image && Number.isFinite(s.time)).map((s) => ({ image: s.image, time: s.time }));
    } catch (_) { return []; }
  }

  markNotesMade(folder, notesDir) {
    const f = path.join(String(folder || ''), 'session.json');
    if (!notesDir || !fs.existsSync(f)) return;
    try {
      const s = JSON.parse(fs.readFileSync(f, 'utf8'));
      s.notes = notesDir;
      fs.writeFileSync(f, JSON.stringify(s, null, 2));
    } catch (_) { /* not a recording */ }
  }

  recordings() {
    const dir = path.join(this.root, 'recordings');
    if (!fs.existsSync(dir)) return [];
    const out = [];
    for (const name of fs.readdirSync(dir)) {
      const folder = path.join(dir, name);
      const f = path.join(folder, 'session.json');
      if (!fs.existsSync(f) || (this.rec && this.rec.dir === folder)) continue;
      try {
        const s = JSON.parse(fs.readFileSync(f, 'utf8'));
        let size = 0;
        for (const file of fs.readdirSync(folder)) size += fs.statSync(path.join(folder, file)).size;
        out.push({ folder, name, title: s.title || name, started: s.started, duration: s.duration || null,
          unfinished: Boolean(s.unfinished), sizeMb: Math.round(size / 1e5) / 10,
          notesMade: Boolean(s.notes && fs.existsSync(s.notes)), notesLater: Boolean(s.notesLater) });
      } catch (_) { /* skip */ }
    }
    return out.sort((a, b) => String(b.started).localeCompare(String(a.started)));
  }

  search(query) {
    const q = String(query || '').toLowerCase().trim();
    if (!q) return this.library();
    return this.library().filter((it) => {
      if ((it.title || '').toLowerCase().includes(q)) return true;
      try {
        return fs.readFileSync(path.join(it.folder, 'notes.md'), 'utf8').toLowerCase().includes(q);
      } catch (_) { return false; }
    });
  }
}

module.exports = { Store, stamp, safeName };
