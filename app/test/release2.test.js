const { test } = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { consentMessage } = require('../src/consent');
const { Settings } = require('../lib/settings');
const { Engine } = require('../lib/engine');
const { Tools } = require('../lib/tools');
const { Store } = require('../lib/store');

const temp = () => fs.mkdtempSync(path.join(os.tmpdir(), 'lnc-'));

test('the message for the class is true for every setting', () => {
  assert.match(consentMessage({ localOnly: true, backend: 'claude-code' }), /nothing is sent/);
  assert.match(consentMessage({ localOnly: false, backend: 'none' }), /nothing is sent/);
  assert.match(consentMessage({ localOnly: false, backend: 'gemini' }), /are sent to an AI service \(Gemini, or another/);
  // The local AI alone is not a promise: without the lock another AI can take over.
  for (const backend of ['ollama', 'auto']) assert.match(consentMessage({ localOnly: false, backend }), /are sent to an AI service\./);
});

test('with the lock on, the engine gets the lock and no keys', () => {
  const dir = temp();
  const settings = new Settings(dir, null);
  settings.update({ apiKey: 'sk-1', geminiKey: 'AIza-1', localOnly: false });
  const engine = new Engine({ app: { isPackaged: false, getPath: () => dir }, settings });
  engine._python = ['python'];
  process.env.ANTHROPIC_API_KEY = 'from the computer';
  try {
    assert.strictEqual(engine._base(['doctor']).env.GEMINI_API_KEY, 'AIza-1');
    assert.strictEqual(engine._base(['doctor']).env.ANTHROPIC_API_KEY, 'sk-1');
    settings.update({ localOnly: true });
    const { env } = engine._base(['doctor']);
    assert.ok(!('GEMINI_API_KEY' in env) && !('ANTHROPIC_API_KEY' in env));
    assert.strictEqual(JSON.parse(fs.readFileSync(engine.writeSettings(), 'utf8')).local_only, true);
  } finally { delete process.env.ANTHROPIC_API_KEY; }
});

test('Gemini never picks up a Google sign-in that is already on the computer', () => {
  const dir = temp();
  assert.strictEqual(new Tools({ dir, shell: {} }).toolEnv('gemini').GEMINI_CLI_HOME, path.join(dir, 'accounts', 'gemini'));
});

test('courses keep their lectures and notice changes', () => {
  const root = temp();
  const store = new Store(() => root);
  for (const n of ['2026-01-02_1', '2026-01-01_1']) {
    fs.mkdirSync(path.join(root, 'notes', n), { recursive: true });
    fs.writeFileSync(path.join(root, 'notes', n, 'meta.json'), JSON.stringify({ title: n }));
  }
  assert.throws(() => store.saveCourse({ name: 'Trees', lectures: ['../../etc'] }), /at least one/);
  const dir = store.saveCourse({ name: 'Trees', lectures: ['2026-01-02_1', '2026-01-01_1', 'gone'] });
  let [c] = store.courses();
  assert.deepStrictEqual(c.lectures.map((l) => l.name), ['2026-01-01_1', '2026-01-02_1']);
  assert.ok(!c.made && !c.stale);
  fs.writeFileSync(path.join(dir, 'meta.json'), JSON.stringify({ lectures: [{ title: 'old', problem: 'x' }] }));
  const later = Date.now() / 1000 + 60;
  fs.utimesSync(path.join(dir, 'meta.json'), later, later);
  [c] = store.courses();
  assert.ok(c.made && !c.stale);
  assert.deepStrictEqual(c.missing, ['old']);
  fs.utimesSync(path.join(root, 'notes', '2026-01-01_1', 'meta.json'), later + 9, later + 9);
  assert.ok(store.courses()[0].stale);
  assert.strictEqual(store.removable(dir).title, 'Trees');
});

test('signing is only used when every part of it is there', () => {
  const { config } = require('../electron-builder.config');
  const plain = config({});
  assert.strictEqual(plain.mac.identity, '-');
  assert.strictEqual(plain.win.target[0].target, 'nsis');
  assert.ok(!plain.appx && !plain.mac.notarize);
  assert.throws(() => config({ CSC_LINK: 'x' }), /CSC_KEY_PASSWORD/);
  const apple = { APPLE_API_KEY: 'k', APPLE_API_KEY_ID: 'i', APPLE_API_ISSUER: 's' };
  assert.throws(() => config(apple), /CSC_LINK/);
  const signed = config({ CSC_LINK: 'x', CSC_KEY_PASSWORD: 'y', ...apple });
  assert.ok(!('identity' in signed.mac) && signed.mac.hardenedRuntime && signed.mac.notarize === true);
  assert.ok(fs.existsSync(path.join(__dirname, '..', signed.mac.entitlements)));
  const store = config({ BUILD_STORE_PACKAGE: '1' });
  assert.deepStrictEqual([store.win.target[0].target, store.appx.publisher], ['appx', 'CN=Test']);
});
