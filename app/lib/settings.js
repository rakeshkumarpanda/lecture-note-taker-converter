// Settings saved in the app's user data folder. The Claude API key is
// encrypted with the operating system's key store (safeStorage).
const fs = require('fs');
const path = require('path');
const os = require('os');

const DEFAULTS = {
  backend: 'auto',              // auto, claude-code, ollama, anthropic-api, none
  ollamaModel: '',
  claudeModel: '',
  depth: 'deep',                // quick, standard, deep
  notesLanguage: 'English',
  spokenLanguage: '',           // empty = detect
  whisperModel: 'auto',
  outputDir: path.join(os.homedir(), 'Documents', 'LectureNotes'),
  pythonPath: '',
  micMode: 'auto',              // auto, hotkey, always, off
  includeTranscript: true,
  customInstructions: '',
  apiKeyEnc: '',
};

class Settings {
  constructor(dir, safeStorage) {
    this.file = path.join(dir, 'settings.json');
    this.safe = safeStorage;
    this.data = { ...DEFAULTS };
    try {
      Object.assign(this.data, JSON.parse(fs.readFileSync(this.file, 'utf8')));
    } catch (_) { /* first run */ }
  }

  save() {
    fs.mkdirSync(path.dirname(this.file), { recursive: true });
    fs.writeFileSync(this.file, JSON.stringify(this.data, null, 2));
  }

  publicView() {
    const { apiKeyEnc, ...rest } = this.data;
    return { ...rest, hasApiKey: Boolean(apiKeyEnc) };
  }

  update(patch) {
    const next = { ...patch };
    if ('apiKey' in next) {
      const key = String(next.apiKey || '').trim();
      delete next.apiKey;
      if (!key) this.data.apiKeyEnc = '';
      else if (this.safe && this.safe.isEncryptionAvailable()) {
        this.data.apiKeyEnc = 'enc:' + this.safe.encryptString(key).toString('base64');
      } else {
        this.data.apiKeyEnc = 'raw:' + Buffer.from(key).toString('base64');
      }
    }
    for (const k of Object.keys(next)) if (k in DEFAULTS) this.data[k] = next[k];
    this.save();
    return this.publicView();
  }

  apiKey() {
    const v = this.data.apiKeyEnc || '';
    try {
      if (v.startsWith('enc:')) return this.safe.decryptString(Buffer.from(v.slice(4), 'base64'));
      if (v.startsWith('raw:')) return Buffer.from(v.slice(4), 'base64').toString();
    } catch (_) { /* key store changed */ }
    return '';
  }

  // Settings file handed to the Python engine (no secrets in it).
  engineSettings() {
    const d = this.data;
    return {
      backend: process.env.LNC_BACKEND || d.backend,
      ollama_model: d.ollamaModel,
      claude_model: d.claudeModel,
      depth: d.depth,
      notes_language: d.notesLanguage,
      language: d.spokenLanguage,
      whisper_model: d.whisperModel,
      include_transcript: d.includeTranscript,
      custom_instructions: d.customInstructions,
    };
  }
}

module.exports = { Settings, DEFAULTS };
