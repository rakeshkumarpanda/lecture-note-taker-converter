// Finds Python and runs the notes engine as a child process.
// The engine prints one JSON object per line: {type, message, percent, ...}.
const { spawn, spawnSync, execFile } = require('child_process');
const fs = require('fs');
const path = require('path');
const readline = require('readline');

function engineDir(app) {
  if (app && app.isPackaged) {
    const bin = path.join(process.resourcesPath, 'engine-bin');
    return fs.existsSync(bin) ? bin : process.resourcesPath;
  }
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

// On Mac the engine ships packed as one archive, because macOS signing does not
// accept the engine's own Python framework inside the app. It is unpacked once
// into the app's data folder, keeping its links and its own signature.
function packedEngine(app) {
  if (!app || !app.isPackaged) return null;
  const tgz = path.join(process.resourcesPath, 'engine-bin.tgz');
  if (!fs.existsSync(tgz)) return null;
  const dir = path.join(app.getPath('userData'), `engine-${app.getVersion()}`);
  return { tgz, dir, exe: path.join(dir, 'lecturenotes', 'lecturenotes') };
}

// The engine bundled inside the installed app (built with PyInstaller). No Python needed.
function bundledEngine(app) {
  const exe = process.platform === 'win32' ? 'lecturenotes.exe' : 'lecturenotes';
  const places = [];
  const packed = packedEngine(app);
  if (packed) places.push(packed.exe);
  if (app && app.isPackaged) places.push(path.join(process.resourcesPath, 'engine-bin', exe));
  places.push(path.join(repoRoot(), 'engine', 'dist', 'lecturenotes', exe));
  return places.find((p) => fs.existsSync(p)) || null;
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
  constructor({ app, settings, vendorDir, extraEnv }) {
    this.app = app;
    this.extraEnv = extraEnv || (() => ({}));
    this.settings = settings;
    this.vendorDir = vendorDir;
    this.child = null;
    this._python = null;
  }

  // Unpacks the Mac engine the first time. Safe to call many times.
  prepare() {
    if (this._prepared) return this._prepared;
    const packed = packedEngine(this.app);
    if (!packed || fs.existsSync(path.join(packed.dir, '.done'))) {
      this._prepared = Promise.resolve();
      return this._prepared;
    }
    this._prepared = new Promise((resolve, reject) => {
      fs.rmSync(packed.dir, { recursive: true, force: true });
      fs.mkdirSync(packed.dir, { recursive: true });
      execFile('tar', ['-xzf', packed.tgz, '-C', packed.dir], { timeout: 10 * 60 * 1000 }, (err) => {
        if (err) { this._prepared = null; return reject(new Error(`Could not unpack the notes engine: ${err.message}`)); }
        fs.writeFileSync(path.join(packed.dir, '.done'), new Date().toISOString());
        // Remove engines left by older versions of the app.
        const parent = path.dirname(packed.dir);
        for (const name of fs.readdirSync(parent)) {
          if (/^engine-/.test(name) && path.join(parent, name) !== packed.dir) {
            fs.rmSync(path.join(parent, name), { recursive: true, force: true });
          }
        }
        this._python = null;
        resolve();
      });
    });
    return this._prepared;
  }

  python() {
    if (!this._python) {
      // A Python chosen in Settings wins, then the bundled engine, then any Python with the engine.
      const chosen = this.settings.data.pythonPath ? findPython(this.settings.data, engineDir(this.app)) : null;
      const bundled = bundledEngine(this.app);
      this._python = chosen || (bundled && !process.env.LECTURENOTES_PYTHON ? [bundled, '__bundled__'] : null)
        || findPython(this.settings.data, engineDir(this.app));
    }
    return this._python;
  }

  resetPython() { this._python = null; }

  // A running job reads this file again before each request, so the lock
  // "only on this computer" works from the moment it is switched on.
  writeSettings() {
    const file = path.join(this.app ? this.app.getPath('userData') : engineDir(this.app), 'engine-settings.json');
    fs.writeFileSync(`${file}.tmp`, JSON.stringify(this.settings.engineSettings(), null, 1));
    fs.renameSync(`${file}.tmp`, file);
    return file;
  }

  _base(args) {
    const py = this.python();
    if (!py) {
      const err = new Error('Python with the notes engine was not found. Run the setup script (see the guide) or set the Python path in Settings.');
      err.code = 'NO_PYTHON';
      throw err;
    }
    const dir = engineDir(this.app);
    const settingsFile = this.writeSettings();
    const full = py[1] === '__bundled__'
      ? [...args, '--settings', settingsFile]
      : [...py.slice(1), '-m', 'lecturenotes', ...args, '--settings', settingsFile];
    const ff = ffmpegPath();
    if (ff) full.push('--ffmpeg', ff);
    // Video sites such as YouTube need a JavaScript engine. The app's own built-in
    // Node.js is lent to the engine for that, so nothing else has to be installed.
    const extra = { LNC_NODE: process.execPath, ELECTRON_RUN_AS_NODE: '1', ...this.extraEnv() };
    // Also as a variable, so "Check setup" finds the app's own copy too.
    if (ff) extra.FFMPEG_PATH = ff;
    const env = engineEnv(dir, extra);
    const keys = { ANTHROPIC_API_KEY: this.settings.apiKey(), GEMINI_API_KEY: this.settings.secret('geminiKeyEnc') };
    for (const [name, key] of Object.entries(keys)) {
      if (this.settings.data.localOnly) delete env[name];
      else if (key) env[name] = key;
    }
    return { cmd: py[0], args: full, cwd: dir, env };
  }

  doctor() {
    const b = this._base(['doctor', '--json']);
    // doctor takes --settings but not --ffmpeg
    const i = b.args.indexOf('--ffmpeg');
    if (i >= 0) b.args.splice(i, 2);
    // Async so the window never freezes while sign-ins are checked.
    return new Promise((resolve, reject) => {
      execFile(b.cmd, b.args, { cwd: b.cwd, env: b.env, timeout: 60000, maxBuffer: 4 << 20, windowsHide: true },
        (err, stdout, stderr) => {
          if (err) return reject(new Error(String(stderr || stdout || err.message || 'engine check failed').slice(-500)));
          try { resolve(JSON.parse(stdout.trim().split('\n').pop())); } catch (e) { reject(e); }
        });
    });
  }

  run(inputs, outDir, onEvent, title = '', checkSlides = false) {
    const args = ['process', ...inputs, '-o', outDir, '--json'];
    if (title) args.push(`--title=${title}`);
    if (checkSlides) args.push('--check-slides');
    if (this.vendorDir) args.push('--vendor', this.vendorDir);
    return this._stream(args, onEvent);
  }

  // `without` lists slide pictures to leave out, as written in material.json.
  rebuild(folder, onEvent, without = []) {
    const args = ['rebuild', folder, '--json', ...without.map((s) => `--without-slide=${s}`)];
    if (this.vendorDir) args.push('--vendor', this.vendorDir);
    return this._stream(args, onEvent);
  }

  // One revision guide and mixed test from several notes folders.
  course(name, folders, outDir, onEvent) {
    const args = ['course', ...folders, '-o', outDir, `--name=${name}`, '--json'];
    if (this.vendorDir) args.push('--vendor', this.vendorDir);
    return this._stream(args, onEvent);
  }

  // Animated teaching slides (PowerPoint) from a finished notes folder.
  slides(folder, onEvent) {
    return this._stream(['slides', folder, '--json'], onEvent);
  }

  ask(folder, question) {
    return this._answer(['ask', folder, question, '--json']);
  }

  // kind is 'summary' or 'cheatsheet'. Writes <kind>.html in the notes folder.
  sheet(folder, kind) {
    const args = ['sheet', folder, kind, '--json'];
    if (this.vendorDir) args.push('--vendor', this.vendorDir);
    return this._answer(args);
  }

  // format is 'gift' (Moodle), 'qti' (Canvas) or 'csv'.
  quiz(folder, format) {
    return this._answer(['quiz', folder, '--format', format, '--json']);
  }

  // Short jobs that reply with one JSON line. They can run while notes are being made.
  _answer(args) {
    const b = this._base(args);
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
      // Notes are made in the background at a lower priority, so a recording
      // that runs at the same time keeps all the computer power it needs.
      try { require('os').setPriority(child.pid, 10); } catch (_) { /* not allowed here */ }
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

module.exports = { Engine, findPython, engineDir, ffmpegPath, bundledEngine };
