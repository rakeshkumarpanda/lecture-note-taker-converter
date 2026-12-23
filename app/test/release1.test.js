const { test } = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFileSync } = require('child_process');
const { SoundWatch, LONG } = require('../src/soundwatch');
const { receiptLines } = require('../src/receipt');
const { readMoments, webAt, playable } = require('../lib/moments');
const { Store } = require('../lib/store');
const { ffmpegPath } = require('../lib/engine');

const temp = () => fs.mkdtempSync(path.join(os.tmpdir(), 'lnc-'));

test('the sound warning comes after a long silence and never from a pause', () => {
  const w = new SoundWatch();
  assert.strictEqual(w.update(0, false, 0), 0);
  assert.strictEqual(w.update(0, false, LONG - 1), 0);
  assert.strictEqual(w.update(0, false, LONG), LONG);
  assert.strictEqual(w.update(0.4, false, LONG + 1), 0);
  assert.strictEqual(w.update(0, true, LONG + 3000), 0);
  assert.strictEqual(w.update(0, false, LONG + 3010), 0, 'the time of the pause does not count');
  assert.strictEqual(w.update(0, false, LONG * 2 + 3000), LONG);
});

test('the receipt says what is missing', () => {
  const lines = receiptLines({ recorded: 3600, covered: 3000, gaps: [{ start: 60, end: 130 }, { start: 3000, end: 3530 }], no_speech: [], parts: 5, failed_parts: [4, 5] });
  assert.match(lines[0].text, /60 minutes.*50 minutes/);
  assert.deepStrictEqual(lines.map((l) => l.bad), [false, false, true, true]);
  assert.match(lines[2].text, /from 50:00 to 58:50/);
  assert.match(lines[3].text, /parts 4, 5 of 5/);
  const mute = receiptLines({ recorded: 90, covered: 0, gaps: [{ start: 0, end: 90 }], no_speech: ['Class'], parts: 1, failed_parts: [] });
  assert.strictEqual(mute.length, 2);
  assert.deepStrictEqual(receiptLines(null), []);
});

test('notes that stopped half way are found again, but only for the same job', () => {
  const root = temp();
  const store = new Store(() => root);
  const file = path.join(root, 'a.mp3');
  fs.writeFileSync(file, 'one');
  const key = store.jobKey([file], 'T', ['auto']);
  const dir = store.newFolder('notes', 'T');
  store.startJob(dir, key);
  assert.strictEqual(store.unfinishedJob(key), null, 'nothing was read yet');
  fs.writeFileSync(path.join(dir, 'material.json'), JSON.stringify({ warnings: [] }));
  assert.strictEqual(store.unfinishedJob(key), dir);
  assert.strictEqual(store.unfinishedJob(store.jobKey([file], 'T', ['small'])), null, 'another speech model');
  fs.writeFileSync(file, 'changed');
  assert.strictEqual(store.unfinishedJob(store.jobKey([file], 'T', ['auto'])), null, 'the file changed');
  fs.writeFileSync(path.join(dir, 'material.json'), JSON.stringify({ warnings: ['Skipped'] }));
  assert.strictEqual(store.unfinishedJob(key), null, 'an input could not be read');
  fs.writeFileSync(path.join(dir, 'material.json'), JSON.stringify({ warnings: [] }));
  fs.writeFileSync(path.join(dir, 'meta.json'), '{}');
  assert.strictEqual(store.unfinishedJob(key), null, 'the notes were finished');
});

test('web videos open at the right time', () => {
  assert.strictEqual(webAt('https://www.youtube.com/watch?v=abc', 65.9), 'https://www.youtube.com/watch?v=abc&t=65s');
  assert.strictEqual(webAt('https://vimeo.com/12', 5), 'https://vimeo.com/12#t=5s');
  assert.strictEqual(webAt('https://example.com/v', 5), null);
  assert.strictEqual(webAt('javascript:alert(1)', 5), null);
  const dir = temp();
  fs.writeFileSync(path.join(dir, 'moments.json'), JSON.stringify({ media: { url: 'https://example.com/v' } }));
  assert.strictEqual(readMoments(dir), null);
});

test('a recording without an index gets a copy of its sound that can be searched', async () => {
  const dir = temp();
  const ff = ffmpegPath() || 'ffmpeg';
  const raw = path.join(dir, 'meeting.webm');
  // Written to a pipe, so it has no length and no index, like a browser recording.
  fs.writeFileSync(raw, execFileSync(ff, ['-loglevel', 'error', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=8', '-c:a', 'libopus', '-f', 'webm', '-live', '1', 'pipe:1']));
  const size = fs.statSync(raw).size;
  const [a, b] = await Promise.all([playable(dir, { path: raw }), playable(dir, { path: raw })]);
  assert.strictEqual(a, b);
  assert.strictEqual(fs.statSync(raw).size, size);
  let info = '';
  try { execFileSync(ff, ['-hide_banner', '-i', a], { stdio: 'pipe' }); } catch (e) { info = String(e.stderr); }
  assert.match(info, /Duration: 00:00:08/);
  assert.match(info, /Audio: opus/);
  await assert.rejects(playable(dir, { path: path.join(dir, 'gone.webm') }), /no longer/);
});
