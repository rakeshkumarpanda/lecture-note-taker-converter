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
    }
    this.rec = { dir, title, files, streams, started: Date.now() };
    return dir;
  }

  writeChunk(kind, buf) {
    const r = this.rec;
    if (!r || !r.streams[kind]) return false;
    r.streams[kind].write(Buffer.from(buf));
    return true;
  }

  async stopRecording({ bookmarks = [], micUsed = false, notes = '' } = {}) {
    const r = this.rec;
    if (!r) throw new Error('No recording is running.');
    await Promise.all(Object.values(r.streams).map((s) => new Promise((res) => s.end(res))));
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
      duration: (Date.now() - r.started) / 1000,
      files,
      bookmarks,
      userNotes: notes,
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
        items.push({
          folder,
          name,
          title: meta.title,
          created: fs.statSync(metaFile).mtimeMs,
          pdf: fs.existsSync(pdf) ? pdf : null,
          html: path.join(folder, meta.html || 'notes.html'),
          flashcards: meta.flashcards ? path.join(folder, meta.flashcards) : null,
          aiUsed: meta.ai_used || [],
          slides: meta.slides,
          questions: meta.questions,
          duration: meta.duration,
        });
      } catch (_) { /* skip broken folders */ }
    }
    return items.sort((a, b) => b.created - a.created);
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
