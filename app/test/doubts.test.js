const { test } = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { Store } = require('../lib/store');

test('questions are on disk as soon as they are typed, and kept on stop', async () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'lnc-'));
  const store = new Store(() => root);
  assert.strictEqual(store.saveDoubts([{ time: 1, text: 'too early' }]), false);
  const dir = store.startRecording('Doubts', ['screen']);
  const read = () => JSON.parse(fs.readFileSync(path.join(dir, 'session.json'), 'utf8'));
  assert.strictEqual(store.saveDoubts([{ time: 12.5, text: ' Why? ' }, { time: 'x', text: 'How?' }, { time: 3, text: ' ' }, null]), true);
  assert.deepStrictEqual(read().doubts, [{ time: 12.5, text: 'Why?' }, { time: 0, text: 'How?' }]);
  assert.strictEqual(read().unfinished, true);
  await store.stopRecording({});
  assert.strictEqual(read().doubts.length, 2);
  assert.strictEqual(read().unfinished, undefined);
});
