// Finds Python and runs the notes engine as a child process.
// The engine prints one JSON object per line: {type, message, percent, ...}.
const { spawn, spawnSync } = require('child_process');
const fs = require('fs');
const path = require('path');
const readline = require('readline');

function engineDir(app) {
  const packaged = path.join(process.resourcesPath || '', 'engine');
  if (app && app.isPackaged && fs.existsSync(packaged)) return packaged;
  return path.resolve(__dirname, '..', '..', 'engine');
}

function repoRoot() {
  return path.resolve(__dirname, '..', '..');
}

function candidates(settings) {
  const isWin = process.platform === 'win32';
  const venvPy = isWin ? ['Scripts', 'python.exe'] : ['bin', 'python'];
  const list = [];
  if (settings && settings.pythonPath) list.push([settings.pythonPath]);
  if (process.env.LECTURENOTES_PYTHON) list.push([process.env.LECTURENOTES_PYTHON]);
  const home = process.env.HOME || process.env.USERPROFILE || '';
  for (const base of [path.join(repoRoot(), '.venv'), path.join(home, '.lecturenotes', 'venv')]) {
    const p = path.join(base, ...venvPy);
    if (fs.existsSync(p)) list.push([p]);
  }
  if (isWin) list.push(['py', '-3'], ['python']);
  else list.push(['python3'], ['python']);
  return list;
}

function findPython(settings, cwd) {
  for (const cmd of candidates(settings)) {
    try {
      const r = spawnSync(cmd[0], [...cmd.slice(1), '-c', 'import lecturenotes, sys; print(sys.version_info[:2] >= (3, 10))'],
        { cwd, env: engineEnv(cwd), encoding: 'utf8', timeout: 20000 });
      if (r.status === 0 && r.stdout.trim() === 'True') return cmd;
    } catch (_) { /* try the next one */ }
  }
  return null;
}

function engineEnv(dir, extra = {}) {
  const env = { ...process.env, PYTHONUNBUFFERED: '1', PYTHONIOENCODING: 'utf-8', ...extra };
  env.PYTHONPATH = dir + (process.env.PYTHONPATH ? path.delimiter + process.env.PYTHONPATH : '');
  return env;
}

function ffmpegPath() {
  try {
    const p = require('ffmpeg-static');
    if (!p) return '';
    const unpacked = p.replace('app.asar', 'app.asar.unpacked');
    return fs.existsSync(unpacked) ? unpacked : p;
  } catch (_) {
    return '';
  }
}

class Engine {
  constructor({ app, settings, vendorDir }) {
    this.app = app;
    this.settings = settings;
    this.vendorDir = vendorDir;
    this.child = null;
    this._python = null;
  }

  python() {
    if (!this._python) this._python = findPython(this.settings.data, engineDir(this.app));
    return this._python;
  }

  resetPython() { this._python = null; }

  _base(args) {
    const py = this.python();
    if (!py) {
      const err = new Error('Python with the notes engine was not found. Run the setup script (see the guide) or set the Python path in Settings.');
      err.code = 'NO_PYTHON';
      throw err;
    }
    const dir = engineDir(this.app);
    const settingsFile = path.join(this.app ? this.app.getPath('userData') : dir, 'engine-settings.json');
    fs.writeFileSync(settingsFile, JSON.stringify(this.settings.engineSettings(), null, 1));
    const full = [...py.slice(1), '-m', 'lecturenotes', ...args, '--settings', settingsFile];
    const ff = ffmpegPath();
    if (ff) full.push('--ffmpeg', ff);
    const extra = {};
    const key = this.settings.apiKey();
    if (key) extra.ANTHROPIC_API_KEY = key;
    return { cmd: py[0], args: full, cwd: dir, env: engineEnv(dir, extra) };
  }

  doctor() {
    const b = this._base(['doctor', '--json']);
    // doctor takes --settings but not --ffmpeg
    const i = b.args.indexOf('--ffmpeg');
    if (i >= 0) b.args.splice(i, 2);
    const r = spawnSync(b.cmd, b.args, { cwd: b.cwd, env: b.env, encoding: 'utf8', timeout: 60000 });
    if (r.status !== 0) throw new Error((r.stderr || r.stdout || 'engine check failed').slice(-500));
    return JSON.parse(r.stdout.trim().split('\n').pop());
  }

  run(inputs, outDir, onEvent) {
    const args = ['process', ...inputs, '-o', outDir, '--json'];
    if (this.vendorDir) args.push('--vendor', this.vendorDir);
    return this._stream(args, onEvent);
  }

  rebuild(folder, onEvent) {
    const args = ['rebuild', folder, '--json'];
    if (this.vendorDir) args.push('--vendor', this.vendorDir);
    return this._stream(args, onEvent);
  }

  ask(folder, question) {
    const b = this._base(['ask', folder, question, '--json']);
    const i = b.args.indexOf('--ffmpeg');
    if (i >= 0) b.args.splice(i, 2);
    return new Promise((resolve) => {
      const child = spawn(b.cmd, b.args, { cwd: b.cwd, env: b.env });
      let out = '';
      child.stdout.on('data', (d) => { out += d.toString(); });
      child.on('close', () => {
        const last = out.trim().split('\n').pop() || '{}';
        try { resolve(JSON.parse(last)); } catch (_) { resolve({ type: 'error', message: out.slice(-400) || 'No answer' }); }
      });
      child.on('error', (e) => resolve({ type: 'error', message: e.message }));
    });
  }

  _stream(args, onEvent) {
    if (this.child) throw new Error('Notes are already being made. Wait for them to finish or cancel.');
    const b = this._base(args);
    return new Promise((resolve, reject) => {
      const child = spawn(b.cmd, b.args, { cwd: b.cwd, env: b.env });
      this.child = child;
      let last = null;
      let stderr = '';
      readline.createInterface({ input: child.stdout }).on('line', (line) => {
        let ev;
        try { ev = JSON.parse(line); } catch (_) { ev = { type: 'info', message: line }; }
        if (ev.type === 'done' || ev.type === 'error') last = ev;
        onEvent(ev);
      });
      child.stderr.on('data', (d) => { stderr = (stderr + d.toString()).slice(-4000); });
      child.on('error', (e) => { this.child = null; reject(e); });
      child.on('close', (code) => {
        this.child = null;
        if (code === 0 && last && last.type === 'done') resolve(last);
        else if (child.killed) reject(new Error('Cancelled'));
        else reject(new Error((last && last.message) || stderr.split('\n').filter(Boolean).slice(-3).join(' ') || `engine exited with code ${code}`));
      });
    });
  }

  cancel() {
    if (this.child) {
      this.child.kill();
      return true;
    }
    return false;
  }
}

module.exports = { Engine, findPython, engineDir, ffmpegPath };
