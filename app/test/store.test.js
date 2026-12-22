const { test } = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { Store, safeName } = require('../lib/store');
const { Settings } = require('../lib/settings');

test('recording writes chunks and a session file', async () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'lnc-'));
  const store = new Store(() => root);
  const dir = store.startRecording('Week 1: Graphs!', ['screen', 'meeting', 'mic']);
  assert.ok(dir.includes('Week_1_Graphs'));
  store.writeChunk('screen', new Uint8Array([1, 2, 3]).buffer);
  store.writeChunk('meeting', new Uint8Array([4]).buffer);
  store.writeChunk('mic', new Uint8Array([5]).buffer);
  const { session } = await store.stopRecording({ bookmarks: [{ time: 3, label: 'exam' }], micUsed: false });
  assert.deepStrictEqual(Object.keys(session.files).sort(), ['meeting', 'screen']);
  assert.ok(!fs.existsSync(path.join(dir, 'mic.webm')), 'unused mic track is deleted');
  const saved = JSON.parse(fs.readFileSync(path.join(dir, 'session.json'), 'utf8'));
  assert.strictEqual(saved.bookmarks[0].label, 'exam');
  assert.strictEqual(fs.readFileSync(path.join(dir, 'screen.webm')).length, 3);
});

test('library lists and searches notes', () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'lnc-'));
  const folder = path.join(root, 'notes', '2026-01-01_Graphs');
  fs.mkdirSync(folder, { recursive: true });
  fs.writeFileSync(path.join(folder, 'meta.json'), JSON.stringify({ title: 'Graph basics', html: 'notes.html', slides: 3 }));
  fs.writeFileSync(path.join(folder, 'notes.md'), '# Graph basics\nDijkstra finds shortest paths.');
  const store = new Store(() => root);
  assert.strictEqual(store.library().length, 1);
  assert.strictEqual(store.search('dijkstra').length, 1);
  assert.strictEqual(store.search('fourier').length, 0);
});

test('settings keep the API key out of the public view and the engine file', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'lnc-'));
  const s = new Settings(dir, null);
  s.update({ apiKey: 'sk-test', depth: 'quick' });
  assert.strictEqual(s.apiKey(), 'sk-test');
  assert.strictEqual(s.publicView().hasApiKey, true);
  assert.ok(!JSON.stringify(s.publicView()).includes('sk-test'));
  assert.ok(!JSON.stringify(s.engineSettings()).includes('sk-test'));
  assert.strictEqual(new Settings(dir, null).data.depth, 'quick');
  assert.strictEqual(safeName('a/b:c d'), 'abc_d');
});

test('a broken recording file does not crash and still stops cleanly', async () => {
  const fs2 = require('fs');
  const os2 = require('os');
  const path2 = require('path');
  const { Store } = require('../lib/store');
  const dir = fs2.mkdtempSync(path2.join(os2.tmpdir(), 'lnc-st-'));
  const st = new Store(() => dir);
  st.startRecording('Broken', ['screen']);
  st.rec.streams.screen.emit('error', new Error('ENOSPC: no space left on device'));
  assert.equal(st.writeChunk('screen', new Uint8Array([1, 2, 3])), false);
  assert.match(st.rec.error, /ENOSPC/);
  const out = await st.stopRecording({});
  assert.ok(out.dir);
});

test('only the app\'s own folders can be removed, never a running recording', async () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'lnc-'));
  const store = new Store(() => root);
  const live = store.startRecording('Live now', ['screen']);
  assert.strictEqual(store.removable(live).ok, false);
  await store.stopRecording({});
  const r = store.removable(live);
  assert.strictEqual(r.ok, true);
  assert.strictEqual(r.title, 'Live now');
  assert.strictEqual(store.removable(root).ok, false);
  assert.strictEqual(store.removable(path.join(root, 'recordings')).ok, false);
  assert.strictEqual(store.removable(os.homedir()).ok, false);
  assert.strictEqual(store.removable(path.join(live, '..', '..', '..')).ok, false);
});

test('a recording remembers when its notes were made', async () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'lnc-'));
  const store = new Store(() => root);
  const dir = store.startRecording('Later', ['screen']);
  store.writeChunk('screen', new Uint8Array([1]).buffer);
  await store.stopRecording({ later: true });
  assert.strictEqual(store.recordings()[0].notesMade, false);
  assert.strictEqual(store.recordings()[0].notesLater, true);
  const notes = store.newFolder('notes', 'Later');
  store.markNotesMade(dir, notes);
  assert.strictEqual(store.recordings()[0].notesMade, true);
});

test('library shows the teaching slides of a lecture', () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'lnc-'));
  const folder = path.join(root, 'notes', '2026-01-01_Graphs');
  fs.mkdirSync(folder, { recursive: true });
  fs.writeFileSync(path.join(folder, 'meta.json'), JSON.stringify({ title: 'Graph basics' }));
  const store = new Store(() => root);
  assert.strictEqual(store.library()[0].deck, null);
  fs.writeFileSync(path.join(folder, 'slides.pptx'), 'x');
  assert.strictEqual(store.library()[0].deck, path.join(folder, 'slides.pptx'));
});

test('a summary PDF older than the notes counts as not made', () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'lnc-'));
  const store = new Store(() => root);
  const notes = path.join(root, 'notes.md');
  const pdf = path.join(root, 'summary.pdf');
  fs.writeFileSync(notes, 'x');
  assert.strictEqual(store.sheetPdf(root, 'summary'), null);
  fs.writeFileSync(pdf, 'x');
  fs.utimesSync(notes, 100, 100);
  fs.utimesSync(pdf, 200, 200);
  assert.strictEqual(store.sheetPdf(root, 'summary'), pdf);
  fs.utimesSync(notes, 300, 300);
  assert.strictEqual(store.sheetPdf(root, 'summary'), null);
});
