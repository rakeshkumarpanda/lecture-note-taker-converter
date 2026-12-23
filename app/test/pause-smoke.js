// Electron check for Pause and Resume: runs the real recorder on a made-up screen,
// meeting sound and mic, pauses several times, then reads the saved files back.
// Each "lesson" part has one beep and one flash at a time the recorder reports.
// Both must sit at that time in all three files, and nothing from a break may appear.
// Run: electron test/pause-smoke.js
const { app, BrowserWindow, ipcMain } = require('electron');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');
const ff = require('ffmpeg-static') || 'ffmpeg';

app.commandLine.appendSwitch('autoplay-policy', 'no-user-gesture-required');
const PARTS = 7;
const LIMIT = 0.25; // seconds a mark may be away from the same moment in a file

// Runs in the page, beside recorder.js.
async function lesson(parts) {
  const { ipcRenderer } = require('electron');
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  window.api = {
    chooseSource: async () => true,
    startRecording: async () => true,
    writeChunk: (kind, buf) => ipcRenderer.invoke('chunk', kind, Buffer.from(buf)),
  };
  const canvas = Object.assign(document.createElement('canvas'), { width: 320, height: 180 });
  const g = canvas.getContext('2d');
  const paint = (v) => { g.fillStyle = `rgb(${v},${v},${v})`; g.fillRect(0, 0, 320, 180); };
  const ctx = new AudioContext();
  const osc = ctx.createOscillator();
  const gain = ctx.createGain();
  gain.gain.value = 0;
  osc.connect(gain);
  osc.start();
  const sound = () => { const d = ctx.createMediaStreamDestination(); gain.connect(d); return d.stream; };
  // A canvas sends a frame only when it changes, like a slide that stays still.
  navigator.mediaDevices.getDisplayMedia = async () => new MediaStream(
    [...canvas.captureStream(10).getTracks(), ...sound().getTracks()]);
  navigator.mediaDevices.getUserMedia = async () => sound();
  const signal = async (back) => {
    paint(255); gain.gain.value = 0.5;
    await wait(200);
    paint(back); gain.gain.value = 0;
  };
  paint(20);
  const rec = new LectureRecorder();
  await rec.start({ title: 'x', sourceId: 'x', micMode: 'always' });
  paint(21);
  const out = [];
  let slide = 20;
  for (let i = 0; i < parts; i++) {
    const from = rec.elapsed();
    await wait(900);
    const at = rec.elapsed();
    await signal(slide);
    await wait(500);
    out.push({ from, at, slide });
    rec.setPaused(true);
    const held = rec.elapsed();
    await wait(300);
    await signal(slide); // happens in the break, so it must not be in the files
    slide = 20 + (i + 1) * 20; // the slide changes in the break and then stays still
    paint(slide);
    await wait(500);
    if (rec.elapsed() !== held) throw new Error('the clock ran during a break');
    if (i < parts - 1) rec.setPaused(false);
  }
  const end = rec.elapsed();
  await rec.stop(); // stopped while paused
  return { out, end };
}

const run = (args) => spawnSync(ff, ['-hide_banner', ...args], { encoding: 'utf8', maxBuffer: 1 << 28 });

function beeps(file) {
  const log = run(['-i', file, '-af', 'silencedetect=noise=-30dB:d=0.1', '-f', 'null', '-']).stderr;
  // The quiet at the end of the file also ends in a "silence_end" line. That is not a beep.
  const ends = [...log.matchAll(/silence_end: ([\d.]+)/g)].map((m) => Number(m[1]));
  return ends.slice(0, -1);
}
function frames(file) {
  const log = run(['-loglevel', 'error', '-i', file, '-fps_mode', 'passthrough', '-vf',
    'signalstats,metadata=print:key=lavfi.signalstats.YAVG:file=-', '-f', 'null', '-']).stdout;
  return [...log.matchAll(/pts_time:([\d.]+)\s+lavfi\.signalstats\.YAVG=([\d.]+)/g)].map((m) => ({ t: Number(m[1]), y: Number(m[2]) }));
}

app.whenReady().then(async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'lnc-pause-'));
  let code = 1;
  try {
    ipcMain.handle('chunk', (_e, kind, buf) => { fs.appendFileSync(path.join(dir, `${kind}.webm`), buf); return true; });
    fs.writeFileSync(path.join(dir, 'page.html'), '<!doctype html><title>Pause test</title>');
    const win = new BrowserWindow({ width: 400, height: 300, webPreferences: { nodeIntegration: true, contextIsolation: false, backgroundThrottling: false } });
    await win.loadFile(path.join(dir, 'page.html'));
    await win.webContents.executeJavaScript(fs.readFileSync(path.join(__dirname, '..', 'src', 'recorder.js'), 'utf8'));
    const { out, end } = await win.webContents.executeJavaScript(`(${lesson})(${PARTS})`, true);
    const problems = [];
    const check = (name, found) => {
      const off = out.map((p, i) => (found[i] === undefined ? NaN : found[i] - p.at));
      console.log(`PAUSE ${name}: found=${found.length} of ${PARTS} offsets=${off.map((x) => x.toFixed(3)).join(' ')}`);
      if (found.length !== PARTS || !off.every((x) => Math.abs(x) <= LIMIT)) problems.push(name);
    };
    check('meeting', beeps(path.join(dir, 'meeting.webm')));
    check('mic', beeps(path.join(dir, 'mic.webm')));
    const fr = frames(path.join(dir, 'screen.webm'));
    check('screen', fr.filter((f, i) => f.y > 200 && !(i && fr[i - 1].y > 200)).map((f) => f.t));
    // A slide that changed in the break must be in the file soon after Resume.
    out.forEach((p, i) => {
      const seen = fr.filter((f) => f.t <= p.from + 0.7).at(-1);
      if (!seen || Math.abs(seen.y - p.slide) > 6) problems.push(`slide ${i + 1} shows ${seen && seen.y}, not ${p.slide}`);
    });
    console.log(`PAUSE recorded=${end.toFixed(1)}s`);
    console.log(problems.length ? `PAUSE FAIL ${problems.join(', ')}` : 'PAUSE PASS');
    code = problems.length ? 1 : 0;
  } catch (e) {
    console.log('PAUSE FAIL', e);
  }
  fs.rmSync(dir, { recursive: true, force: true });
  app.exit(code);
});
