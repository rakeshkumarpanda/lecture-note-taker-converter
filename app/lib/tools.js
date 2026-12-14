// Installs and signs in to the AI tools that write the notes with the user's own
// subscription: Claude Code (Claude), Codex (ChatGPT) and Gemini CLI (Google).
//
// Everything happens inside the app. The tools are installed into the app's own
// folder with a bundled copy of npm, run by the app's built-in Node.js
// (ELECTRON_RUN_AS_NODE), so the user needs no terminal, Node.js or admin rights.
const { spawn } = require('child_process');
const fs = require('fs');
const path = require('path');

const TOOLS = {
  claude: {
    pkg: '@anthropic-ai/claude-code',
    label: 'Claude',
    plan: 'Claude Pro or Max',
    loginArgs: ['auth', 'login', '--claudeai'],
    logoutArgs: ['auth', 'logout'],
  },
  codex: {
    pkg: '@openai/codex',
    label: 'ChatGPT',
    plan: 'ChatGPT Plus, Pro, Business or Edu',
    loginArgs: ['login'],
    logoutArgs: ['logout'],
  },
  gemini: {
    pkg: '@google/gemini-cli',
    label: 'Gemini',
    plan: 'any Google account (Google AI Pro gives more use)',
    loginArgs: null, // Gemini CLI signs in from its own first screen, see loginGemini()
    logoutArgs: null,
  },
};

class Tools {
  constructor({ dir, shell }) {
    this.dir = dir; // <userData>/tools
    this.shell = shell;
    this.busy = new Map();
  }

  // The installed app carries a full copy of npm next to it (resources/npm).
  npmCli() {
    const packed = process.resourcesPath && path.join(process.resourcesPath, 'npm', 'bin', 'npm-cli.js');
    if (packed && fs.existsSync(packed)) return packed;
    return require.resolve('npm/bin/npm-cli.js');
  }

  nodeEnv(extra = {}) {
    return { ...process.env, ELECTRON_RUN_AS_NODE: '1', ...extra };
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
    if (/\.(c|m)?js$/.test(file)) return { cmd: [process.execPath, file], env: { ELECTRON_RUN_AS_NODE: '1' } };
    return { cmd: [file], env: {} };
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
          onLine(`The download stopped. Trying again (${attempt + 1} of 3)…`);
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
      const feed = (d) => d.toString().split(/\r?\n/).filter(Boolean).forEach(onLine);
      child.stdout.on('data', feed);
      child.stderr.on('data', feed);
      child.on('error', reject);
      child.on('close', (code) => {
        if (code === 0 && this.locate(name)) resolve(true);
        else reject(new Error(`Installing ${t.label} failed (code ${code}). Check your internet connection and try again.`));
      });
    });
  }

  // Runs the tool's sign-in. The tool opens the browser itself. Any web address it
  // prints is opened too, in case it could not.
  login(name, onLine = () => {}) {
    if (name === 'gemini') return this.loginGemini(onLine);
    const t = TOOLS[name];
    const loc = this.locate(name) || { cmd: [name], env: {} };
    return new Promise((resolve, reject) => {
      const child = spawn(loc.cmd[0], [...loc.cmd.slice(1), ...t.loginArgs], {
        env: { ...process.env, ...loc.env, BROWSER: process.env.BROWSER || '' },
        shell: process.platform === 'win32' && /\.cmd$/i.test(loc.cmd[0]),
      });
      this.busy.set(name, child);
      const opened = new Set();
      const feed = (d) => {
        for (const line of d.toString().split(/\r?\n/).filter(Boolean)) {
          onLine(line);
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
      child.on('error', reject);
      const timer = setTimeout(() => child.kill(), 10 * 60 * 1000);
      child.on('close', (code) => {
        clearTimeout(timer);
        this.busy.delete(name);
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

  cancel(name) {
    const c = this.busy.get(name);
    if (c) c.kill();
  }
}

module.exports = { Tools, TOOLS };
