// Installs and signs in to the AI tools that write the notes with the user's own
// subscription: Claude Code (Claude), Codex (ChatGPT) and Gemini CLI (Google).
//
// Everything happens inside the app. The tools are installed into the app's own
// folder with a bundled copy of npm, run by the app's built-in Node.js
// (ELECTRON_RUN_AS_NODE), so the user needs no terminal, Node.js or admin rights.
const { spawn } = require('child_process');
const fs = require('fs');
const path = require('path');

const LOGIN_LIMIT_MS = 5 * 60 * 1000;

const TOOLS = {
  claude: {
    pkg: '@anthropic-ai/claude-code',
    label: 'Claude',
    plan: 'Claude Pro or Max',
    loginArgs: ['auth', 'login', '--claudeai'],
    logoutArgs: ['auth', 'logout'],
    // The app keeps its own Claude sign-in and settings, apart from any Claude
    // Code the user set up by hand. Settings there (a custom server address or
    // proxy) cannot then break the notes.
    homeVar: 'CLAUDE_CONFIG_DIR',
    testArgs: ['-p', 'Reply with the single word OK.', '--output-format', 'text'],
    // Variables that send Claude's traffic somewhere else. Cleared for the app's copy.
    clearVars: ['ANTHROPIC_BASE_URL', 'ANTHROPIC_AUTH_TOKEN', 'ANTHROPIC_API_KEY', 'CLAUDE_CODE_USE_BEDROCK', 'CLAUDE_CODE_USE_VERTEX'],
  },
  codex: {
    pkg: '@openai/codex',
    label: 'ChatGPT',
    plan: 'ChatGPT Plus, Pro, Business or Edu',
    loginArgs: ['login'],
    logoutArgs: ['logout'],
    homeVar: 'CODEX_HOME',
    testArgs: ['exec', '--skip-git-repo-check', 'Reply with the single word OK.'],
    clearVars: ['OPENAI_BASE_URL', 'OPENAI_API_KEY'],
  },
  gemini: {
    pkg: '@google/gemini-cli',
    label: 'Gemini',
    plan: 'any Google account (Google AI Pro gives more use)',
    loginArgs: null, // Gemini CLI signs in from its own first screen, see loginGemini()
    logoutArgs: null,
    testArgs: ['-p', 'Reply with the single word OK.'],
    clearVars: [],
  },
};

class Tools {
  constructor({ dir, shell }) {
    this.dir = dir; // <userData>/tools
    this.shell = shell;
    this.busy = new Map();
    this.proxy = {}; // set by main.js from the computer's own proxy setting
    this.onEvent = () => {}; // set by main.js to pass sign-in events to the window
  }

  // Folder where the app keeps a tool's own sign-in, or null if the tool has none.
  home(name) {
    const t = TOOLS[name];
    if (!t || !t.homeVar) return null;
    const dir = path.join(this.dir, 'accounts', name);
    fs.mkdirSync(dir, { recursive: true });
    return dir;
  }

  // Extra environment for a tool installed by the app. A null value means
  // "remove this variable".
  toolEnv(name) {
    const t = TOOLS[name];
    const p = this.pathWithNode();
    const env = { ...this.proxy, [p.key]: p.value };
    for (const k of t.clearVars || []) env[k] = null;
    const home = this.home(name);
    if (home) env[t.homeVar] = home;
    return env;
  }

  // Applies toolEnv() to a full environment.
  static merge(base, extra) {
    const env = { ...base };
    for (const [k, v] of Object.entries(extra)) {
      if (v === null || v === undefined) delete env[k];
      else env[k] = v;
    }
    return env;
  }

  // The installed app carries a full copy of npm next to it (resources/npm).
  npmCli() {
    const packed = process.resourcesPath && path.join(process.resourcesPath, 'npm', 'bin', 'npm-cli.js');
    if (packed && fs.existsSync(packed)) return packed;
    return path.join(__dirname, '..', 'node_modules', 'npm', 'bin', 'npm-cli.js');
  }

  // Most computers have no Node.js. Some tools run "node" while installing (Claude
  // Code downloads its program that way). A small "node" command is made here that
  // runs the app's own built-in Node.js, and put first on PATH.
  nodeShim() {
    const dir = path.join(this.dir, 'node-bin');
    try {
      fs.mkdirSync(dir, { recursive: true });
      if (process.platform === 'win32') {
        const body = `@echo off\r\nset ELECTRON_RUN_AS_NODE=1\r\n"${process.execPath}" %*\r\n`;
        const f = path.join(dir, 'node.cmd');
        if (!fs.existsSync(f) || fs.readFileSync(f, 'utf8') !== body) fs.writeFileSync(f, body);
      } else {
        const body = `#!/bin/sh\nELECTRON_RUN_AS_NODE=1 exec "${process.execPath}" "$@"\n`;
        const f = path.join(dir, 'node');
        if (!fs.existsSync(f) || fs.readFileSync(f, 'utf8') !== body) fs.writeFileSync(f, body, { mode: 0o755 });
        fs.chmodSync(f, 0o755);
      }
    } catch (_) { /* the tool may still work without it */ }
    return dir;
  }

  pathWithNode() {
    const key = Object.keys(process.env).find((k) => k.toUpperCase() === 'PATH') || 'PATH';
    return { key, value: this.nodeShim() + path.delimiter + (process.env[key] || '') };
  }

  nodeEnv(extra = {}) {
    const p = this.pathWithNode();
    return { ...process.env, ELECTRON_RUN_AS_NODE: '1', [p.key]: p.value, ...extra };
  }

  // The command that runs a tool installed by the app, or null.
  locate(name) {
    const t = TOOLS[name];
    const pkgDir = path.join(this.dir, 'node_modules', ...t.pkg.split('/'));
    const pj = path.join(pkgDir, 'package.json');
    if (!fs.existsSync(pj)) return null;
    let bin;
    try {
      const data = JSON.parse(fs.readFileSync(pj, 'utf8'));
      bin = typeof data.bin === 'string' ? data.bin : Object.values(data.bin || {})[0];
    } catch (_) { return null; }
    if (!bin) return null;
    const file = path.join(pkgDir, bin);
    if (!fs.existsSync(file)) return null;
    // A .js entry runs on the app's own Node.js. A native program runs as it is.
    const env = this.toolEnv(name);
    if (/\.(c|m)?js$/.test(file)) return { cmd: [process.execPath, file], env: { ...env, ELECTRON_RUN_AS_NODE: '1' } };
    return { cmd: [file], env };
  }

  // Environment for the Python engine, so it finds the tools installed here.
  engineEnv() {
    const env = {};
    for (const name of Object.keys(TOOLS)) {
      const loc = this.locate(name);
      if (loc) env[`LNC_TOOL_${name.toUpperCase()}`] = JSON.stringify(loc);
    }
    return env;
  }

  installed() {
    const out = {};
    for (const name of Object.keys(TOOLS)) out[name] = Boolean(this.locate(name));
    return out;
  }

  // Installs a tool, trying twice more if the download is cut off.
  async install(name, onLine = () => {}) {
    let lastErr;
    for (let attempt = 1; attempt <= 3; attempt++) {
      try {
        return await this.installOnce(name, onLine);
      } catch (e) {
        lastErr = e;
        if (attempt < 3) {
          onLine(`That did not work (${e.message.slice(0, 160)}). Trying again (${attempt + 1} of 3)…`);
          await new Promise((r) => setTimeout(r, attempt * 5000));
        }
      }
    }
    throw lastErr;
  }

  installOnce(name, onLine = () => {}) {
    const t = TOOLS[name];
    if (!t) return Promise.reject(new Error(`Unknown tool ${name}`));
    fs.mkdirSync(this.dir, { recursive: true });
    if (!fs.existsSync(path.join(this.dir, 'package.json'))) {
      fs.writeFileSync(path.join(this.dir, 'package.json'), JSON.stringify({ name: 'lecture-notes-tools', private: true }));
    }
    const args = [this.npmCli(), 'install', '--prefix', this.dir, '--no-audit', '--no-fund', '--loglevel', 'warn', `${t.pkg}@latest`];
    return new Promise((resolve, reject) => {
      const child = spawn(process.execPath, args, { env: this.nodeEnv(), cwd: this.dir });
      const lastLines = [];
      const feed = (d) => d.toString().split(/\r?\n/).filter(Boolean).forEach((l) => {
        lastLines.push(l); if (lastLines.length > 20) lastLines.shift();
      });
      const started = Date.now();
      const tick = setInterval(() => onLine(`Still setting up ${t.label}… ${Math.round((Date.now() - started) / 1000)} s`), 15000);
      child.on('close', () => clearInterval(tick));
      child.stdout.on('data', feed);
      child.stderr.on('data', feed);
      child.on('error', reject);
      child.on('close', (code) => {
        if (code === 0 && this.locate(name)) resolve(true);
        else reject(new Error(`Setting up ${t.label} did not finish (code ${code}). ${explain(lastLines.join(' '), code)}`));
      });
    });
  }

  // Runs the tool's sign-in. The tool opens the browser itself. Any web address it
  // prints is opened too, in case it could not.
  async login(name, onLine = () => {}) {
    // A copy found elsewhere on the computer is not used for signing in. The app
    // installs its own copy first, so the sign-in always belongs to this app.
    if (!this.locate(name)) {
      onLine(`Getting ${TOOLS[name].label} ready inside the app first. This takes a minute or two.`);
      await this.install(name, onLine);
    }
    if (name === 'gemini') return this.loginGemini(onLine);
    const t = TOOLS[name];
    const loc = this.locate(name);
    return new Promise((resolve, reject) => {
      const child = spawn(loc.cmd[0], [...loc.cmd.slice(1), ...t.loginArgs], {
        env: Tools.merge({ ...process.env, BROWSER: process.env.BROWSER || '' }, loc.env),
        shell: process.platform === 'win32' && /\.cmd$/i.test(loc.cmd[0]),
      });
      this.busy.set(name, child);
      let codeAsked = false;
      const opened = new Set();
      const feed = (d) => {
        for (const line of d.toString().split(/\r?\n/).filter(Boolean)) {
          // Claude shows a code on its web page when it cannot hand the sign-in back
          // by itself. The app then shows a box to paste it in.
          if (/paste.*code|enter.*code|code here/i.test(line)) {
            if (!codeAsked) { codeAsked = true; this.onEvent({ type: 'need-code', name }); }
            continue;
          }
          if (/https:\/\/|success|logged|signed|error|fail/i.test(line)) onLine(line);
          const m = line.match(/https:\/\/\S+/);
          if (m && !opened.has(m[0])) {
            opened.add(m[0]);
            // Give the tool a moment to open the browser on its own first.
            setTimeout(() => { if (child.exitCode === null) this.shell.openExternal(m[0]); }, 2500);
          }
        }
      };
      child.stdout.on('data', feed);
      child.stderr.on('data', feed);
      child.on('error', (e) => reject(new Error(friendly(e, t.label))));
      // A sign-in that is not finished in 5 minutes is stopped, so it never blocks the app.
      let timedOut = false;
      const timer = setTimeout(() => { timedOut = true; child.kill(); }, LOGIN_LIMIT_MS);
      child.on('close', (code) => {
        clearTimeout(timer);
        this.busy.delete(name);
        this.onEvent({ type: 'login-done', name });
        if (timedOut) return reject(new Error(`Sign in to ${t.label} was not finished within 5 minutes, so it was stopped. Press Sign in to try again.`));
        if (child.cancelled) return reject(new Error('Sign in was cancelled.'));
        resolve(code === 0);
      });
    });
  }

  // Gemini CLI has no separate sign-in command. Its first screen asks how to sign
  // in, so it is opened in a small terminal window where the user picks
  // "Sign in with Google" once. After that the app uses it without any window.
  loginGemini(onLine) {
    const loc = this.locate('gemini');
    if (!loc) return Promise.reject(new Error('Install Gemini first.'));
    const q = (s) => `"${s.replace(/"/g, '\\"')}"`;
    const run = loc.cmd.map(q).join(' ');
    onLine('A window opens. Choose "Sign in with Google", finish in your browser, then close that window.');
    if (process.platform === 'darwin') {
      const script = `ELECTRON_RUN_AS_NODE=1 ${run}`.replace(/\\/g, '\\\\').replace(/"/g, '\\"');
      spawn('osascript', ['-e', `tell application "Terminal" to do script "${script}"`, '-e', 'tell application "Terminal" to activate']);
    } else if (process.platform === 'win32') {
      spawn('cmd.exe', ['/c', 'start', '"Gemini sign in"', 'cmd', '/k', `set ELECTRON_RUN_AS_NODE=1&& ${run}`],
        { shell: false, windowsVerbatimArguments: true });
    } else {
      spawn('x-terminal-emulator', ['-e', `env ELECTRON_RUN_AS_NODE=1 ${run}`], { detached: true });
    }
    return Promise.resolve(true);
  }

  // Sends one tiny question and reports in plain words whether the answer came back.
  test(name, extraEnv = {}) {
    const t = TOOLS[name];
    const loc = this.locate(name);
    if (!loc) return Promise.resolve({ ok: false, message: `${t.label} is not set up in the app yet. Press Connect.` });
    return new Promise((resolve) => {
      const child = spawn(loc.cmd[0], [...loc.cmd.slice(1), ...t.testArgs], {
        env: Tools.merge(process.env, { ...loc.env, ...extraEnv }), cwd: this.home(name) || this.dir, stdio: ['ignore', 'pipe', 'pipe'],
      });
      let out = '';
      const keep = (d) => { out = (out + d.toString()).slice(-4000); };
      child.stdout.on('data', keep);
      child.stderr.on('data', keep);
      const timer = setTimeout(() => child.kill(), 120 * 1000);
      child.on('error', (e) => { clearTimeout(timer); resolve({ ok: false, message: friendly(e, t.label) }); });
      child.on('close', (code) => {
        clearTimeout(timer);
        if (code === 0 && /\bok\b/i.test(out)) resolve({ ok: true, message: `${t.label} answered. It is connected and ready to write notes.` });
        else resolve({ ok: false, message: `${t.label} did not answer. ${explain(out, code)}` });
      });
    });
  }

  // The code the user copied from the sign-in web page.
  sendCode(name, code) {
    const c = this.busy.get(name);
    if (!c || !c.stdin || c.stdin.destroyed) return false;
    c.stdin.write(String(code).trim() + '\n');
    return true;
  }

  cancel(name) {
    const c = this.busy.get(name);
    if (c) { c.cancelled = true; c.kill(); }
    return Boolean(c);
  }
}

// Plain words for the errors people actually see.
function friendly(e, label) {
  if (e && e.code === 'ENOENT') return `${label} is not set up in the app yet. Press Connect to set it up.`;
  return (e && e.message) || String(e);
}

function explain(out, code) {
  const text = String(out || '');
  const last = text.trim().split(/\r?\n/).filter(Boolean).slice(-2).join(' ').slice(0, 300);
  if (/ECONNREFUSED|connection refused/i.test(text)) return 'The connection was refused before it reached the AI. Check that a firewall, antivirus web shield or content blocker is not blocking this app, then press Test again.';
  if (/ENOTFOUND|EAI_AGAIN|getaddrinfo/i.test(text)) return 'This computer could not find the AI on the internet. Check your internet connection.';
  if (/ETIMEDOUT|timed out|timeout/i.test(text)) return 'The internet connection is too slow or blocked. Try again in a minute.';
  if (/not logged in|log ?in|sign(ed)? in|authenticat|unauthori[sz]ed|401|invalid api key|oauth/i.test(text)) return 'You are not signed in. Press Sign in.';
  if (/usage limit|rate limit|quota|429/i.test(text)) return 'Your plan has reached its usage limit for now. Try later or pick another AI.';
  if (/certificate|SSL|self.signed/i.test(text)) return 'A security program on this computer is changing the internet connection. Allow this app in it.';
  return last ? `It said: ${last}` : `It stopped with code ${code}.`;
}

module.exports = { Tools, TOOLS, explain };
