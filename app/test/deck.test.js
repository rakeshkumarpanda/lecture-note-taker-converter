const { test } = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { Store } = require('../lib/store');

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
