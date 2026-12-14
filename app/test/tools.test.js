const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { Tools, explain } = require('../lib/tools');

test('each AI keeps its own sign-in folder and ignores stray settings', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'tools-'));
  const t = new Tools({ dir, shell: {} });
  t.proxy = { HTTPS_PROXY: 'http://proxy.example:8080' };
  const env = t.toolEnv('claude');
  assert.strictEqual(env.CLAUDE_CONFIG_DIR, path.join(dir, 'accounts', 'claude'));
  assert.ok(fs.existsSync(env.CLAUDE_CONFIG_DIR));
  assert.strictEqual(env.ANTHROPIC_BASE_URL, null);
  assert.strictEqual(env.HTTPS_PROXY, 'http://proxy.example:8080');
  assert.strictEqual(t.toolEnv('codex').CODEX_HOME, path.join(dir, 'accounts', 'codex'));
  const merged = Tools.merge({ ANTHROPIC_BASE_URL: 'http://127.0.0.1:9', PATH: '/bin' }, env);
  assert.ok(!('ANTHROPIC_BASE_URL' in merged));
  assert.strictEqual(merged.PATH, '/bin');
});

test('test results are explained in plain words', () => {
  assert.match(explain('API Error: Connection refused (ECONNREFUSED)', 1), /refused/);
  assert.match(explain('Invalid API key · Please run /login', 1), /not signed in/);
  assert.match(explain('getaddrinfo ENOTFOUND api.anthropic.com', 1), /internet/);
  assert.match(explain('', 3), /code 3/);
});

test('testing an AI that is not set up asks to connect', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'tools-'));
  const r = await new Tools({ dir, shell: {} }).test('claude');
  assert.strictEqual(r.ok, false);
  assert.match(r.message, /Connect/);
});
