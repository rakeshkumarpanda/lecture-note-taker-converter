const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { Settings } = require('../lib/settings');

test('model and effort choices reach the notes engine, keys never do', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'lnc-set-'));
  const s = new Settings(dir, null);
  s.update({ claudeModel: 'opus', claudeEffort: 'xhigh', chatgptModel: 'gpt-x', chatgptEffort: 'high',
    geminiModel: 'pro', ollamaThink: 'off', anthropicEffort: 'max', apiKey: 'sk-secret', notAField: 1 });
  const e = s.engineSettings();
  assert.equal(e.claude_model, 'opus');
  assert.equal(e.claude_effort, 'xhigh');
  assert.equal(e.chatgpt_model, 'gpt-x');
  assert.equal(e.chatgpt_effort, 'high');
  assert.equal(e.gemini_model, 'pro');
  assert.equal(e.ollama_think, 'off');
  assert.equal(e.anthropic_effort, 'max');
  assert.equal(e.anthropic_model, 'claude-sonnet-5-6');
  assert.ok(!JSON.stringify(e).includes('sk-secret'));
  assert.equal(new Settings(dir, null).data.claudeEffort, 'xhigh');
  assert.ok(!('notAField' in s.data));
});
