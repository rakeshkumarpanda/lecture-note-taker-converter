// Settings saved in the app's user data folder. The Claude API key is
// encrypted with the operating system's key store (safeStorage).
const fs = require('fs');
const path = require('path');
const os = require('os');

const DEFAULTS = {
  backend: 'auto',              // auto, claude-code, chatgpt, gemini, ollama, anthropic-api, none
  // Model and effort for each AI. Empty means that AI's own default.
  claudeModel: '',
  claudeEffort: '',
  chatgptModel: '',
  chatgptEffort: '',
  geminiModel: '',
  ollamaModel: '',
  ollamaThink: '',
  anthropicModel: 'claude-sonnet-5-5',
  anthropicEffort: '',
  depth: 'deep',                // quick, standard, deep
  notesLanguage: 'English',
  spokenLanguage: '',           // empty = detect
  whisperModel: 'auto',
  outputDir: path.join(os.homedir(), 'Documents', 'LectureNotes'),
  pythonPath: '',
  micMode: 'auto',              // auto, hotkey, always, off
  includeTranscript: true,
  boardCapture: true,           // also save full boards (handwriting, drawn diagrams)
  makeSlides: false,            // also make teaching slides with every new set of notes
  checkSlides: false,           // show the slide pictures before the AI writes
  localOnly: false,             // never send anything to an AI on the internet
  customInstructions: '',
  apiKeyEnc: '',
  geminiKeyEnc: '',
  welcomed: false,
  toured: false,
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
    const { apiKeyEnc, geminiKeyEnc, ...rest } = this.data;
    return { ...rest, hasApiKey: Boolean(apiKeyEnc), hasGeminiKey: Boolean(geminiKeyEnc) };
  }

  update(patch) {
    const next = { ...patch };
    for (const [field, store] of [['apiKey', 'apiKeyEnc'], ['geminiKey', 'geminiKeyEnc']]) {
      if (!(field in next)) continue;
      const key = String(next[field] || '').trim();
      delete next[field];
      if (!key) this.data[store] = '';
      else if (this.safe && this.safe.isEncryptionAvailable()) {
        this.data[store] = 'enc:' + this.safe.encryptString(key).toString('base64');
      } else {
        this.data[store] = 'raw:' + Buffer.from(key).toString('base64');
      }
    }
    for (const k of Object.keys(next)) if (k in DEFAULTS) this.data[k] = next[k];
    this.save();
    return this.publicView();
  }

  apiKey() {
    return this.secret('apiKeyEnc');
  }

  secret(field) {
    const v = this.data[field] || '';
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
      claude_model: d.claudeModel,
      claude_effort: d.claudeEffort,
      chatgpt_model: d.chatgptModel,
      chatgpt_effort: d.chatgptEffort,
      gemini_model: d.geminiModel,
      ollama_model: d.ollamaModel,
      ollama_think: d.ollamaThink,
      anthropic_model: d.anthropicModel || 'claude-sonnet-5-5',
      anthropic_effort: d.anthropicEffort,
      local_only: Boolean(d.localOnly),
      depth: d.depth,
      notes_language: d.notesLanguage,
      language: d.spokenLanguage,
      whisper_model: d.whisperModel,
      include_transcript: d.includeTranscript,
      board_capture: d.boardCapture !== false,
      custom_instructions: d.customInstructions,
    };
  }
}

module.exports = { Settings, DEFAULTS };
