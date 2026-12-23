// Lecture Notes Converter: Electron main process.
const {
  app, BrowserWindow, ipcMain, desktopCapturer, session, dialog, shell, globalShortcut,
  powerSaveBlocker, safeStorage, systemPreferences, Notification, Tray, Menu, nativeImage,
} = require('electron');
const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');
const { execFile } = require('child_process');

const { Settings } = require('./lib/settings');
const { Engine } = require('./lib/engine');
const { Store } = require('./lib/store');
const { htmlToPdf, countPages } = require('./lib/pdf');
const { captureLink, cancelCapture } = require('./lib/playback');
const { readMoments, webAt, playable } = require('./lib/moments');
const { Tools, TOOLS } = require('./lib/tools');

const HOTKEYS = { mic: 'CommandOrControl+Shift+M', bookmark: 'CommandOrControl+Shift+B', question: 'CommandOrControl+Shift+D' };

let win = null;
let tray = null;
let settings;
let engine;
let tools;
let store;
let chosenSourceId = null;
let blockerId = null;

// ------------------------------------------------------------ command line mode
// electron . --render-pdf notes.html notes.pdf [most pages]   (used by tests and power users)
const cliIndex = process.argv.indexOf('--render-pdf');
if (cliIndex > 0) {
  app.disableHardwareAcceleration();
  app.whenReady().then(async () => {
    const [html, pdf, maxPages] = process.argv.slice(cliIndex + 1);
    try {
      await htmlToPdf(path.resolve(html), path.resolve(pdf), { maxPages: Number(maxPages) || 0 });
      console.log(`PDF written: ${pdf}`);
      app.exit(0);
    } catch (e) {
      console.error(e);
      app.exit(1);
    }
  });
} else {
  if (process.argv.includes('--smoke-test')) {
    // A fake mic, so the voice switch can be tested on machines without one.
    app.commandLine.appendSwitch('use-fake-device-for-media-stream');
  }
  startApp();
}

// ------------------------------------------------------------ helpers
function vendorDir() {
  // Copy KaTeX and Mermaid once, so notes pages work without internet.
  const dst = path.join(app.getPath('userData'), 'vendor');
  try {
    const katexDist = path.dirname(require.resolve('katex/dist/katex.min.js'));
    const mermaidJs = require.resolve('mermaid/dist/mermaid.min.js');
    if (!fs.existsSync(path.join(dst, 'katex', 'katex.min.js'))) {
      fs.mkdirSync(dst, { recursive: true });
      fs.cpSync(katexDist, path.join(dst, 'katex'), { recursive: true });
    }
    fs.copyFileSync(mermaidJs, path.join(dst, 'mermaid.min.js'));
    return dst;
  } catch (e) {
    console.warn('Offline formula and diagram files not found, the notes page will use the internet copy.', e.message);
    return null;
  }
}

function send(channel, payload) {
  if (win && !win.isDestroyed()) win.webContents.send(channel, payload);
}

function notify(title, body) {
  if (Notification.isSupported()) new Notification({ title, body, silent: true }).show();
}

function registerHotkeys() {
  globalShortcut.register(HOTKEYS.mic, () => send('hotkey', 'mic'));
  globalShortcut.register(HOTKEYS.bookmark, () => send('hotkey', 'bookmark'));
  globalShortcut.register(HOTKEYS.question, askQuestion);
}

function unregisterHotkeys() {
  globalShortcut.unregister(HOTKEYS.mic);
  globalShortcut.unregister(HOTKEYS.bookmark);
  globalShortcut.unregister(HOTKEYS.question);
}

// Opens the question box on the floating bar, or in the main window when there is no bar.
function askQuestion() {
  if (miniBar && !miniBar.isDestroyed()) {
    miniBar.show();
    miniBar.focus();
    miniBar.webContents.send('mini:open-ask');
  } else if (win) {
    win.show();
    win.focus();
    send('hotkey', 'question');
  }
}

let micOnState = false;
let pausedState = false;
let miniBar = null;

function setTrayRecording(on) {
  if (!tray) return;
  tray.setToolTip(!on ? 'Lecture Notes' : pausedState ? 'Lecture Notes: paused'
    : `Lecture Notes: recording${micOnState ? ', your voice is captured' : ''}`);
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: !on ? 'Not recording' : pausedState ? 'Paused' : 'Recording…', enabled: false },
    { label: 'Show window', click: () => { if (win) { win.show(); win.focus(); } } },
    ...(on ? [
      { label: 'Capture my voice (Ctrl/Cmd+Shift+M)', type: 'checkbox', checked: micOnState, click: () => send('hotkey', 'mic') },
      { label: 'Add a question (Ctrl/Cmd+Shift+D)', click: askQuestion },
      { label: 'Mark this moment (Ctrl/Cmd+Shift+B)', click: () => send('hotkey', 'bookmark') },
      { label: pausedState ? 'Resume recording' : 'Pause recording', click: () => send('hotkey', 'pause') },
      { label: 'Stop and make notes', click: () => send('hotkey', 'stop') },
    ] : []),
    { type: 'separator' },
    { label: 'Quit', click: () => app.quit() },
  ]));
}

// A small bar that floats above the meeting window, so the voice switch is
// always one click away without leaving the call.
const BAR = { width: 600, height: 64, ask: 48, quiet: 30 };
const barShows = { ask: false, quiet: false };
function layoutBar() {
  if (!miniBar || miniBar.isDestroyed()) return;
  const [x, y] = miniBar.getPosition();
  const height = BAR.height + (barShows.ask ? BAR.ask : 0) + (barShows.quiet ? BAR.quiet : 0);
  if (miniBar.getSize()[1] !== height) miniBar.setBounds({ x, y, width: BAR.width, height });
}
function openMiniBar() {
  if (miniBar && !miniBar.isDestroyed()) return;
  const { screen } = require('electron');
  const area = screen.getPrimaryDisplay().workArea;
  const { width, height } = BAR;
  Object.assign(barShows, { ask: false, quiet: false });
  miniBar = new BrowserWindow({
    width, height,
    x: Math.round(area.x + (area.width - width) / 2),
    y: area.y + 12,
    frame: false, resizable: false, minimizable: false, maximizable: false, fullscreenable: false,
    alwaysOnTop: true, skipTaskbar: true, transparent: false, hasShadow: true, focusable: true,
    backgroundColor: '#202124',
    title: 'Lecture Notes recording bar',
    // On a Mac a panel can take typing without bringing the whole app in front of the call.
    ...(process.platform === 'darwin' ? { type: 'panel' } : {}),
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, sandbox: false },
  });
  miniBar.setAlwaysOnTop(true, 'screen-saver');
  miniBar.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });
  // Keep the bar itself out of the screen recording, so it never covers a slide.
  miniBar.setContentProtection(true);
  miniBar.loadFile(path.join(__dirname, 'src', 'mini.html'));
  miniBar.on('closed', () => { miniBar = null; });
}

function closeMiniBar() {
  if (miniBar && !miniBar.isDestroyed()) miniBar.close();
  miniBar = null;
}

// Slides come after the notes, so a problem here never costs the user their notes.
async function addSlides(outDir, onEvent) {
  try {
    const done = await engine.slides(outDir, onEvent);
    return { deck: path.join(outDir, done.deck), deckSlides: done.deck_slides, deckAi: done.deck_ai };
  } catch (e) {
    const why = e.message === 'Cancelled' ? 'The slides were cancelled.' : `The slides could not be made (${e.message}).`;
    onEvent({ type: 'warning', message: `${why} The notes are ready. To make slides from them, press Make slides in My notes.` });
    return {};
  }
}

// Paths of the files that come with the notes.
function outputs(done, dir) {
  const at = (name) => (name ? path.join(dir, name) : null);
  return { outDir: dir, html: at('notes.html'), quiz: Boolean(done.study), flashcardsPath: at(done.flashcards), phonePath: at(done.phone),
    srtPath: at((done.subtitles || []).find((f) => f.endsWith('.srt'))) };
}

// Shows the slide pictures and waits for the answer. The window itself goes on
// after some minutes, so the notes do not wait for ever.
let slideCheck = null; // { id, done, cancel }
async function checkSlides(outDir) {
  const found = store.seenSlides(outDir);
  if (!found.length || !win || win.isDestroyed()) return [];
  const slides = found.map((s) => ({ ...s, thumb: thumb(path.join(outDir, s.image)) }));
  const id = `${Date.now()}`;
  notify('Check the slides', 'The notes go on by themselves in 10 minutes.');
  try {
    return await new Promise((resolve, reject) => {
      slideCheck = { id, done: (without) => resolve(found.map((s) => s.image).filter((i) => without.includes(i))), cancel: () => reject(new Error('Cancelled')) };
      send('slides:check', { id, slides });
    });
  } finally { slideCheck = null; }
}
function thumb(file) {
  const img = nativeImage.createFromPath(file);
  return img.isEmpty() ? '' : `data:image/jpeg;base64,${img.resize({ width: 420 }).toJPEG(80).toString('base64')}`;
}
ipcMain.on('slides:checked', (_e, id, without) => { if (slideCheck && slideCheck.id === id) slideCheck.done(without || []); });

async function makeNotes(inputs, title, slides = false, check = false) {
  // With slides, the notes fill the first part of the progress bar and the slides the rest.
  const share = slides ? 0.7 : 1;
  const scaled = (from, part) => (ev) => send('engine:event',
    typeof ev.percent === 'number' ? { ...ev, percent: from + ev.percent * part } : ev);
  const toWindow = scaled(0, share);
  await refreshProxy();
  const d = settings.data;
  const key = store.jobKey(inputs, title, [d.whisperModel, d.spokenLanguage, d.boardCapture]);
  const started = store.unfinishedJob(key);
  const outDir = started || store.newFolder('notes', title);
  if (!started) store.startJob(outDir, key);
  send('engine:event', { type: 'step', message: 'Starting', percent: 0, outDir });
  if (started) send('engine:event', { type: 'info', message: 'These notes were started before. Going on from there, without listening again.' });
  await engine.prepare();
  const needs = [];
  const onEvent = (ev) => {
    if (ev.type === 'need' && ev.what === 'playback' && ev.url) needs.push(ev.url);
    toWindow(ev);
  };
  let done;
  let firstError = null;
  try {
    // A recording has its name saved with it.
    done = started ? { check_slides: check }
      : await engine.run(inputs, outDir, onEvent, inputs.some((i) => store.isRecording(i)) ? '' : title, check);
  } catch (e) {
    if (!needs.length || /Cancelled/.test(e.message)) throw e;
    firstError = e;
  }
  if (needs.length) {
    // A link could not be downloaded. Play it in a hidden window instead and
    // make the notes again with what was recorded.
    const replaced = [...inputs];
    for (const url of [...new Set(needs)]) {
      const file = path.join(outDir, `played-${replaced.indexOf(url) + 1}.webm`);
      try {
        await playLink(url, file);
        const i = replaced.indexOf(url);
        if (i >= 0) replaced[i] = file; else replaced.push(file);
      } catch (e) {
        if (/Cancelled/.test(e.message)) throw e;
        send('engine:event', { type: 'warning', message: `Playing ${url} in the background did not work: ${e.message}` });
      }
    }
    if (replaced.some((x, i) => x !== inputs[i])) {
      send('engine:event', { type: 'step', message: 'Making the notes from the played video', percent: 5 });
      done = await engine.run(replaced, outDir, toWindow, title, check);
    } else if (firstError) {
      throw firstError;
    }
  }
  // The inputs are read and kept. What is left is writing the notes.
  if ('check_slides' in done) done = await engine.rebuild(outDir, toWindow, done.check_slides ? await checkSlides(outDir) : []);
  toWindow({ type: 'step', message: 'Making the PDF', percent: 97 });
  const pdf = await makePdf(outDir);
  const deck = slides ? await addSlides(outDir, scaled(70, 0.3)) : {};
  const result = {
    ...done,
    ...deck,
    ...outputs(done, outDir),
    pdf,
  };
  notify('Your notes are ready', done.title || 'Lecture notes');
  return result;
}

// Plays a video link in a hidden, muted window and records it (see lib/playback.js).
async function playLink(url, file) {
  send('engine:event', { type: 'step', message: 'The link could not be downloaded. Playing it in the background instead.', percent: 3 });
  send('engine:event', { type: 'info', message: 'This takes as long as the video. You can minimise the app. Your speakers stay silent.' });
  let lastSent = 0;
  return captureLink(url, file, {
    onProgress: (st) => {
      if (st.warning) return send('engine:event', { type: 'warning', message: st.warning });
      const now = Date.now();
      if (now - lastSent < 3000) return;
      lastSent = now;
      const d = Number.isFinite(st.d) && st.d > 0 ? st.d : 0;
      const pct = d ? Math.min(45, 3 + (42 * st.t) / d) : 3;
      const fmt = (x) => `${Math.floor(x / 60)}:${String(Math.floor(x % 60)).padStart(2, '0')}`;
      send('engine:event', {
        type: 'step',
        message: st.ad ? 'Waiting for an advert to finish' : `Playing in the background: ${fmt(st.t || 0)}${d ? ' of ' + fmt(d) : ''}`,
        percent: pct,
      });
    },
  });
}

// The PDF is tried twice. If it still fails, the notes are kept and can be opened
// and printed from the browser, or the PDF made again later from My notes.
async function makePdf(outDir) {
  const pdf = path.join(outDir, 'notes.pdf');
  for (let attempt = 1; attempt <= 2; attempt++) {
    try {
      await htmlToPdf(path.join(outDir, 'notes.html'), pdf);
      return pdf;
    } catch (e) {
      if (attempt === 2) {
        send('engine:event', { type: 'warning', message: `The PDF could not be made (${e.message}). Press "Open notes" and then "Open in browser" to read and print them, or make the PDF again from My notes.` });
      }
    }
  }
  return null;
}

// ------------------------------------------------------------ notes window
// Notes open in the app's own window, where each topic, slide and question can play
// its moment of the recording. "Open in browser" is one click away.
const viewers = new Map(); // window contents id -> { file, folder }
function openViewer(file, folder = null) {
  if (!fs.existsSync(file)) return false;
  const view = new BrowserWindow({
    width: 1000, height: 860, title: 'Notes', icon: path.join(__dirname, 'src', 'icon.png'), autoHideMenuBar: true,
    webPreferences: { preload: path.join(__dirname, 'lib', 'viewer-preload.js'), contextIsolation: true, sandbox: true },
  });
  const id = view.webContents.id;
  viewers.set(id, { file, folder });
  view.on('closed', () => viewers.delete(id));
  const outside = (url) => { if (/^https?:\/\//.test(url)) shell.openExternal(url); };
  view.webContents.setWindowOpenHandler(({ url }) => { outside(url); return { action: 'deny' }; });
  view.webContents.on('will-navigate', (e, url) => { e.preventDefault(); outside(url); });
  view.loadFile(file);
  return view;
}

// ------------------------------------------------------------ app
function startApp() {
  if (!app.requestSingleInstanceLock()) {
    app.quit();
    return;
  }
  app.on('second-instance', () => { if (win) { win.show(); win.focus(); } });

  app.whenReady().then(() => {
    settings = new Settings(app.getPath('userData'), safeStorage);
    store = new Store(() => settings.data.outputDir);
    tools = new Tools({ dir: path.join(app.getPath('userData'), 'tools'), shell });
    refreshProxy();
    tools.onEvent = (ev) => send('ai:event', ev);
    engine = new Engine({ app, settings, vendorDir: vendorDir(), extraEnv: () => tools.engineEnv() });

    // Screen and computer sound for getDisplayMedia. 'loopback' records what the
    // computer plays (the meeting), never the mic.
    session.defaultSession.setDisplayMediaRequestHandler((request, callback) => {
      desktopCapturer.getSources({ types: ['screen', 'window'] }).then((sources) => {
        const src = sources.find((s) => s.id === chosenSourceId) || sources.find((s) => s.id.startsWith('screen')) || sources[0];
        if (!src) return callback({});
        const opts = { video: src };
        if (process.platform === 'win32' || process.platform === 'darwin') opts.audio = 'loopback';
        callback(opts);
      }).catch(() => callback({}));
    });
    session.defaultSession.setPermissionRequestHandler((wc, permission, cb) => {
      cb(['media', 'display-capture', 'notifications', 'clipboard-sanitized-write'].includes(permission));
    });

    win = new BrowserWindow({
      width: 1180,
      height: 820,
      minWidth: 880,
      minHeight: 620,
      title: 'Lecture Notes Converter',
      backgroundColor: '#f7f8fa',
      webPreferences: {
        preload: path.join(__dirname, 'preload.js'),
        contextIsolation: true,
        sandbox: false,
        backgroundThrottling: false, // keep recording when minimised
      },
    });
    win.loadFile(path.join(__dirname, 'src', 'index.html'));
    if (process.argv.includes('--smoke-test')) runSmokeTest();
    const linkArg = process.argv.find((a) => a.startsWith('--smoke-link='));
    if (linkArg) runLinkTest(linkArg.slice('--smoke-link='.length));
    win.on('close', (e) => {
      if (store.rec) {
        const choice = dialog.showMessageBoxSync(win, {
          type: 'warning', buttons: ['Keep recording in the background', 'Stop and quit'], defaultId: 0,
          message: 'A recording is running.',
          detail: 'Keep it running in the background, or stop it and quit. Stopping now keeps what was recorded so far.',
        });
        if (choice === 0) { e.preventDefault(); win.hide(); }
      }
    });

    try {
      tray = new Tray(nativeImage.createFromPath(path.join(__dirname, 'src', 'icon.png')).resize({ width: 16, height: 16 }));
      setTrayRecording(false);
    } catch (_) { tray = null; }
  });

  app.on('will-quit', () => {
    globalShortcut.unregisterAll();
    if (store && store.rec) store.abortRecording();
  });
  app.on('window-all-closed', () => app.quit());
}

// ------------------------------------------------------------ smoke test
// electron . --smoke-link=<url> : makes notes from a link the engine cannot
// download, so the background player must step in. Prints LINK PASS or LINK FAIL.
async function runLinkTest(url) {
  try {
    const r = await makeNotes([url], 'Link test');
    const ok = r && r.html && fs.existsSync(r.html) && r.pdf && fs.existsSync(r.pdf)
      && fs.readdirSync(r.outDir).some((f) => f.startsWith('played-'));
    console.log(`LINK ${ok ? 'PASS' : 'FAIL'} slides=${r.slides} pdf=${r.pdf}`);
    app.exit(ok ? 0 : 1);
  } catch (e) {
    console.log('LINK FAIL', e.message);
    app.exit(1);
  }
}

// electron . --smoke-test : records the screen for a few seconds through the real
// UI, stops, makes notes and checks that a PDF came out. Used in CI.
function runSmokeTest() {
  const js = (code) => win.webContents.executeJavaScript(code, true);
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  win.webContents.once('did-finish-load', async () => {
    try {
      for (let i = 0; i < 40 && !(await js("document.querySelectorAll('.source').length")); i++) await wait(250);
      const shot = async (name) => {
        if (!process.env.LNC_SCREENSHOTS) return;
        const img = await win.webContents.capturePage();
        fs.writeFileSync(path.join(process.env.LNC_SCREENSHOTS, `${name}.png`), img.toPNG());
      };
      await wait(1500);
      await shot('1-record');
      await js("document.querySelector('#consent').click(); for (const box of ['#rec-slides', '#rec-check']) if (!document.querySelector(box).checked) document.querySelector(box).click(); document.querySelector('#rec-title').value = 'Smoke test';");
      const mode = process.env.LNC_SMOKE_MIC || 'hotkey';
      await js(`document.querySelector('input[name=mic][value=${mode}]').click()`);
      await js("document.querySelector('#rec-start').click()");
      for (let i = 0; i < 40 && (await js("document.querySelector('#rec-live').classList.contains('hidden')")); i++) await wait(250);
      if (await js("document.querySelector('#rec-live').classList.contains('hidden')")) throw new Error('recording did not start');
      await wait(1500);
      // Voice switch: on in the main window, then off from the floating bar.
      await js("document.querySelector('#mic-switch').click()");
      await wait(800);
      const micOn = await js("document.querySelector('#voice-state').textContent");
      const barState = miniBar ? await miniBar.webContents.executeJavaScript("document.getElementById('mic-label').textContent", true) : 'no bar';
      if (miniBar && process.env.LNC_SCREENSHOTS) {
        fs.writeFileSync(path.join(process.env.LNC_SCREENSHOTS, '2b-minibar.png'), (await miniBar.webContents.capturePage()).toPNG());
      }
      await shot('2-recording');
      if (miniBar) await miniBar.webContents.executeJavaScript("document.getElementById('mic').click()", true);
      await wait(800);
      const micOff = await js("document.querySelector('#voice-state').textContent");
      console.log(`SMOKE voice: main="${micOn}" bar="${barState}" after bar click="${micOff}"`);
      const offText = mode === 'auto' ? 'My voice: Automatic' : 'Capture my voice: OFF';
      if (micOn !== 'Capture my voice: ON' || barState !== 'My voice: ON' || micOff !== offText) {
        throw new Error('voice switch did not work');
      }
      await wait(1000);
      await wait(2500);
      await js("document.querySelector('#bookmark').click()");
      // Questions: one from the main window, one from the bar, one left in the bar when Stop is pressed.
      await js(`(() => { const b = document.querySelector('#doubt-text'); b.value = 'Why is a < b here?';
        b.dispatchEvent(new Event('input')); document.querySelector('#doubt-add').click(); })()`);
      const bar = miniBar ? (code) => miniBar.webContents.executeJavaScript(code, true) : null;
      if (bar) {
        askQuestion();
        await wait(400);
        const typed = (text) => `(() => { const b = document.getElementById('ask-text'); b.value = '${text}'; b.dispatchEvent(new Event('input')); })()`;
        await bar(typed('What if the list is empty?'));
        if (process.env.LNC_SCREENSHOTS) {
          fs.writeFileSync(path.join(process.env.LNC_SCREENSHOTS, '2c-ask.png'), (await miniBar.webContents.capturePage()).toPNG());
        }
        await bar("document.getElementById('ask-row').requestSubmit()");
        await wait(1500);
        console.log(`SMOKE ask button="${await bar("document.getElementById('ask').textContent")}" bar height=${miniBar.getSize()[1]}`);
        await bar(typed('Still typing this one'));
        await wait(200);
      }
      await shot('2d-questions');
      // A break: paused from the floating bar (or the window), resumed from the window.
      const press = "document.querySelector('#rec-pause').click()";
      if (bar) await bar("document.getElementById('pause').click()"); else await js(press);
      await wait(600);
      const clock = () => js('state.recorder.elapsed()');
      const [held, word] = [await clock(), await js("document.querySelector('#rec-state').textContent")];
      if (bar && process.env.LNC_SCREENSHOTS) {
        fs.writeFileSync(path.join(process.env.LNC_SCREENSHOTS, '2e-paused-bar.png'), (await miniBar.webContents.capturePage()).toPNG());
      }
      await js('window.scrollTo(0, 0)');
      await shot('2f-paused');
      await wait(3000);
      const [after, barWord] = [await clock(), bar ? await bar("document.getElementById('pause').textContent") : 'Resume'];
      await js(press);
      await wait(2000);
      const [ran, wordAfter] = [await clock(), await js("document.querySelector('#rec-state').textContent")];
      console.log(`SMOKE pause: "${word}" bar="${barWord}" clock ${held} to ${after}, then "${wordAfter}" ${ran}`);
      if (word !== 'Paused' || barWord !== 'Resume' || held !== after || wordAfter !== 'Recording' || ran < after + 1.5) {
        throw new Error('pause did not work');
      }
      // The warning for a long silence shows in the window and makes the bar taller.
      await js('SoundWatch.prototype.realUpdate = SoundWatch.prototype.update; SoundWatch.prototype.update = () => 130; true');
      await wait(900);
      const quiet = await js("document.querySelector('#rec-quiet').textContent");
      const quietBar = bar ? [await bar("document.getElementById('quiet').textContent"), miniBar.getSize()[1]] : [quiet, 0];
      if (bar && process.env.LNC_SCREENSHOTS) {
        fs.writeFileSync(path.join(process.env.LNC_SCREENSHOTS, '2g-quiet-bar.png'), (await miniBar.webContents.capturePage()).toPNG());
      }
      await js('SoundWatch.prototype.update = SoundWatch.prototype.realUpdate; true');
      await wait(900);
      console.log(`SMOKE quiet="${quiet}" bar=${JSON.stringify(quietBar)} then ${bar ? miniBar.getSize()[1] : 0}`);
      if (!quiet || quietBar[0] !== quiet || (bar && (quietBar[1] <= BAR.height || miniBar.getSize()[1] >= quietBar[1]))) throw new Error('the sound warning did not show');
      const stoppedAt = await clock();
      await js("document.querySelector('#rec-stop').click()");
      let asked = 0;
      for (let i = 0; i < 480; i++) {
        if (!asked && await js("!document.querySelector('#slide-check').classList.contains('hidden')")) {
          asked = await js("document.querySelectorAll('#slide-pick img').length");
          await wait(300);
          await shot('2h-check-slides');
          await js("document.querySelector('#slide-go').click()");
        }
        const done = await js("!document.querySelector('#prog-done').classList.contains('hidden') || !document.querySelector('#prog-close').classList.contains('hidden')");
        if (done) break;
        await wait(250);
      }
      await shot('3-done');
      console.log(`SMOKE slide check asked=${asked}`);
      if (!asked) throw new Error('the slides were not shown for a check');
      const title = await js("document.querySelector('#prog-title').textContent");
      const step = await js("document.querySelector('#prog-step').textContent");
      const log = await js("Array.from(document.querySelectorAll('#prog-log li')).map(l => l.textContent).join('\\n')");
      console.log(`SMOKE title=${title} step=${step}\n${log}`);
      const lib = store.library();
      let ok = title === 'Your notes are ready' && lib.length && lib[0].pdf && fs.existsSync(lib[0].pdf);
      // Teaching slides came with the notes, and can be made again from My notes.
      const withNotes = await js("!document.querySelector('#dl-deck').classList.contains('hidden')") && Boolean(lib[0] && lib[0].deck);
      const slides = lib[0] ? await js(`api.makeSlides(${JSON.stringify(lib[0].folder)})`) : {};
      console.log(`SMOKE slides with notes=${withNotes} again=${slides.ok} count=${slides.result && slides.result.deckSlides} ${slides.error || ''}`);
      ok = ok && withNotes && slides.ok && fs.existsSync(slides.result.deck) && Boolean(store.library()[0].deck);
      // Library, recordings list and "Ask about these notes"
      await js("document.querySelector('#prog-close').click(); document.querySelector('[data-tab=library]').click()");
      await wait(1500);
      await shot('4-library');
      const cards = await js("document.querySelectorAll('#library .note-card').length");
      const recs = await js("document.querySelectorAll('#recordings .note-card').length");
      const answer = await js(`api.ask(${JSON.stringify(lib[0] ? lib[0].folder : '')}, 'What is the main idea?')`);
      console.log(`SMOKE library=${cards} recordings=${recs} ask=${answer && answer.type}`);
      for (const [kind, max] of [['summary', 5], ['cheatsheet', 3]]) {
        const r = await js(`api.sheet(${JSON.stringify(lib[0] ? lib[0].folder : '')}, '${kind}')`);
        const pages = r.ok ? countPages(fs.readFileSync(r.pdf)) : 0;
        console.log(`SMOKE ${kind} pages=${pages} ${r.error || ''}`);
        ok = ok && pages >= 1 && pages <= max;
      }
      const rdir = store.recordings()[0];
      const sess = rdir ? JSON.parse(fs.readFileSync(path.join(rdir.folder, 'session.json'), 'utf8')) : {};
      console.log(`SMOKE voiceSpans=${JSON.stringify(sess.voiceSpans)} files=${Object.keys(sess.files || {})}`);
      ok = ok && cards >= 1 && recs >= 1 && answer && answer.type === 'answer'
        && Array.isArray(sess.voiceSpans) && sess.voiceSpans.length === 1 && sess.voiceSpans[0].end > sess.voiceSpans[0].start
        && Boolean(sess.files && sess.files.mic);
      console.log(`SMOKE duration=${sess.duration} recorder=${stoppedAt}`);
      ok = ok && Math.abs(sess.duration - stoppedAt) < 1;
      const md = lib[0] ? fs.readFileSync(lib[0].markdown, 'utf8') : '';
      console.log(`SMOKE doubts=${JSON.stringify(sess.doubts)}`);
      ok = ok && sess.doubts.length === (bar ? 3 : 1) && sess.doubts.every((d) => d.time > 0)
        && md.includes('## Your questions') && md.includes(`my-question-${sess.doubts.length}`);
      // One lecture as a course, with its guide, and the quiz as a Moodle file.
      const saved = await js(`api.saveCourse({ name: 'Smoke course', lectures: [${JSON.stringify(lib[0].name)}] })`);
      await js("document.querySelector('[data-tab=library]').click()");
      await wait(600);
      await js("[...document.querySelectorAll('#courses .note-card button')].find((b) => b.textContent === 'Make guide').click()");
      for (let i = 0; i < 240 && !(store.courses().find((c) => c.folder === saved.folder) || {}).pdf; i++) await wait(250);
      await wait(800);
      await shot('4b-course-done');
      await js("document.querySelector('#prog-close').click(); document.querySelector('#courses').scrollIntoView()");
      await wait(500);
      await shot('4c-courses');
      const course = store.courses().find((c) => c.folder === saved.folder);
      const quiz = await js(`api.quizFile(${JSON.stringify(saved.folder)}, 'gift')`);
      console.log(`SMOKE course pdf=${course.pdf} stale=${course.stale} quiz=${quiz.ok} ${quiz.error || ''}`);
      ok = ok && Boolean(course.pdf) && !course.stale && quiz.ok && fs.readFileSync(quiz.file, 'utf8').includes('\\\\(c^2');
      // The lock switches every AI on the internet off, at once.
      await js("document.querySelector('[data-tab=settings]').click()");
      await wait(4000);
      const tall = win.getSize();
      win.setSize(1180, 1000);
      await js("window.scrollTo(0, 0); if (document.querySelector('#s-spokenLanguage').length < 90) throw new Error('languages are missing')");
      await wait(400);
      await shot('7-settings');
      await js("document.querySelector('#s-localOnly').click()");
      for (let i = 0; i < 40 && (await js("document.querySelectorAll('#ai-cards .ai-card.off').length")) !== 4; i++) await wait(250);
      await wait(1500);
      await shot('7b-locked');
      const [off, badge] = await js("[document.querySelectorAll('#ai-cards .ai-card.off').length, document.querySelector('#ai-badge').textContent]");
      const lockFile = JSON.parse(fs.readFileSync(engine.writeSettings(), 'utf8')).local_only;
      await js("document.querySelector('#s-localOnly').click()");
      win.setSize(...tall);
      console.log(`SMOKE lock off cards=${off} badge="${badge}" engine=${lockFile}`);
      ok = ok && off === 4 && lockFile && badge.startsWith('Only on this computer');
      ok = (await smokeViewers(lib[0], js, wait)) && ok;
      console.log(ok ? `SMOKE PASS ${lib[0].pdf}` : 'SMOKE FAIL');
      app.exit(ok ? 0 : 1);
    } catch (e) {
      console.error('SMOKE FAIL', e);
      app.exit(1);
    }
  });
}

// The notes window plays a moment of the recording, and the sample opens and draws its formulas.
async function smokeViewers(note, js, wait) {
  const opened = async (call, name) => {
    await js(call);
    const id = [...viewers.keys()].pop();
    const view = BrowserWindow.getAllWindows().find((w) => w.webContents.id === id);
    const run = (code) => view.webContents.executeJavaScript(code, true);
    for (let i = 0; i < 60 && !(await run('window.__notesReady === true').catch(() => false)); i++) await wait(250);
    await wait(500);
    const shot = async (n) => {
      if (process.env.LNC_SCREENSHOTS) fs.writeFileSync(path.join(process.env.LNC_SCREENSHOTS, `${n}.png`), (await view.webContents.capturePage()).toPNG());
    };
    await shot(name);
    return { view, run, shot };
  };
  const notes = await opened(`api.openNotes(${JSON.stringify(note.folder)})`, '5-notes-window');
  const hear = await notes.run("document.querySelectorAll('.lnc-hear').length");
  await notes.run("[...document.querySelectorAll('.lnc-hear')].pop().click()");
  await wait(2500);
  const [at, length] = await notes.run("(() => { const a = document.querySelector('audio'); return a ? [a.currentTime, a.duration] : [0, 0]; })()");
  await notes.shot('5b-playing');
  notes.view.close();
  const sample = await opened('api.openSample()', '6-sample');
  const [maths, drawn, bars] = await sample.run("[document.querySelectorAll('.katex').length, document.querySelectorAll('pre.mermaid svg').length, document.querySelectorAll('.lnc-bar').length]");
  sample.view.close();
  console.log(`SMOKE hear buttons=${hear} at=${at} of ${length}; sample maths=${maths} diagrams=${drawn}`);
  console.log(`SMOKE receipt=${JSON.stringify(note.receipt)} phone=${Boolean(note.phone)} srt=${note.srt}`);
  return hear >= 4 && at > 0.5 && length > 5 && maths > 5 && drawn === 2 && bars === 0
    && Boolean(note.receipt) && note.receipt.recorded > 5 && Boolean(note.phone) && fs.existsSync(note.phone);
}

// ------------------------------------------------------------ IPC
ipcMain.handle('app:info', () => ({
  platform: process.platform,
  smoke: process.argv.includes('--smoke-test'),
  version: app.getVersion(),
  hotkeys: HOTKEYS,
  outputDir: settings.data.outputDir,
  screenAccess: process.platform === 'darwin' ? systemPreferences.getMediaAccessStatus('screen') : 'granted',
  micAccess: process.platform === 'darwin' ? systemPreferences.getMediaAccessStatus('microphone') : 'granted',
}));

ipcMain.handle('settings:get', () => settings.publicView());
ipcMain.handle('settings:set', (_e, patch) => {
  const v = settings.update(patch || {});
  if (patch && 'pythonPath' in patch) engine.resetPython();
  if (patch && 'localOnly' in patch) engine.writeSettings();
  return v;
});

// ------------------------------------------------------------ AI accounts
ipcMain.handle('ai:tools', () => {
  const installed = tools.installed();
  return Object.entries(TOOLS).map(([name, t]) => ({ name, label: t.label, plan: t.plan, installedByApp: installed[name] }));
});
// Free local AI: Ollama is a normal app the user installs from its website.
// Once it runs, the model is downloaded here with a progress line, no terminal.
const OLLAMA = 'http://127.0.0.1:11434';
const OLLAMA_MODEL = 'qwen3:8b';
async function pullOllamaModel() {
  try {
    await fetch(`${OLLAMA}/api/version`);
  } catch (_) {
    shell.openExternal('https://ollama.com/download');
    return { ok: false, error: 'Install Ollama from the page that just opened, start it, then press this button again.' };
  }
  const chosen = settings.data.ollamaModel;
  const model = chosen && !(settings.data.localOnly && /cloud$/i.test(chosen)) ? chosen : OLLAMA_MODEL;
  send('ai:log', { name: 'ollama', line: `Downloading ${model}. This is a few GB and can take a while.` });
  const res = await fetch(`${OLLAMA}/api/pull`, { method: 'POST', body: JSON.stringify({ model, stream: true }) });
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = '';
  let lastPct = -1;
  let last = {};
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    const lines = buf.split('\n');
    buf = lines.pop();
    for (const l of lines) {
      if (!l.trim()) continue;
      try { last = JSON.parse(l); } catch (_) { continue; }
      if (last.error) return { ok: false, error: last.error };
      const pct = last.total ? Math.floor((100 * (last.completed || 0)) / last.total) : -1;
      if (pct >= 0 && pct !== lastPct && pct % 5 === 0) {
        lastPct = pct;
        send('ai:log', { name: 'ollama', line: `${last.status} ${pct}%` });
      } else if (pct < 0) {
        send('ai:log', { name: 'ollama', line: last.status });
      }
    }
  }
  return last.status === 'success' ? { ok: true } : { ok: false, error: 'The download stopped. Press the button again to continue.' };
}

ipcMain.handle('ai:install', async (_e, name) => {
  if (name === 'ollama') {
    try { return await pullOllamaModel(); } catch (e) { return { ok: false, error: e.message }; }
  }
  try {
    await tools.install(name, (line) => send('ai:log', { name, line }));
    return { ok: true };
  } catch (e) {
    return { ok: false, error: e.message };
  }
});
ipcMain.handle('ai:test', async (_e, name) => {
  await refreshProxy();
  const extra = {};
  if (name === 'gemini') {
    const key = settings.secret('geminiKeyEnc');
    if (key) extra.GEMINI_API_KEY = key;
  }
  return tools.test(name, extra);
});
// Google AI Studio gives a free Gemini key in the browser.
ipcMain.handle('ai:geminiWeb', async () => {
  if (!tools.locate('gemini')) await tools.install('gemini', (line) => send('ai:log', { name: 'gemini', line }));
  shell.openExternal('https://aistudio.google.com/apikey');
  return true;
});
// Some computers reach the internet only through a proxy set in system settings.
// The browser part of the app follows it by itself, the AI tools do not, so it is
// passed on to them. With no proxy, stray proxy variables are cleared.
async function refreshProxy() {
  try {
    const rule = await session.defaultSession.resolveProxy('https://api.anthropic.com');
    const m = /^(PROXY|HTTPS)\s+([^;\s]+)/i.exec(rule || '');
    if (m) {
      const url = `${m[1].toUpperCase() === 'HTTPS' ? 'https' : 'http'}://${m[2]}`;
      tools.proxy = { HTTPS_PROXY: url, HTTP_PROXY: url, https_proxy: url, http_proxy: url };
    } else if (/^DIRECT/i.test(rule || '')) {
      tools.proxy = { HTTPS_PROXY: null, HTTP_PROXY: null, https_proxy: null, http_proxy: null, ALL_PROXY: null, all_proxy: null };
    }
  } catch (_) { /* keep what we had */ }
}
ipcMain.handle('ai:loginCode', (_e, name, code) => tools.sendCode(name, code));
ipcMain.handle('ai:login', async (_e, name) => {
  try {
    const ok = await tools.login(name, (line) => send('ai:log', { name, line }));
    return { ok };
  } catch (e) {
    return { ok: false, error: e.message };
  }
});
// Models and effort levels shown on each AI card. Lists that the tools can
// report themselves (ChatGPT, free local AI) are read live, the rest are fixed.
const EFFORTS = {
  low: 'Low (fastest)', medium: 'Medium', high: 'High', xhigh: 'Extra high', max: 'Max (slowest, uses the most of your plan)',
};
const effortList = (keys) => keys.filter((k) => EFFORTS[k]).map((id) => ({ id, label: EFFORTS[id] }));
let modelCache = null;
async function listChatgptModels() {
  if (settings.data.localOnly) return null;
  // Installed by the app, or already on this computer.
  const loc = tools.locate('codex') || { cmd: ['codex'], env: {} };
  return new Promise((resolve) => {
    execFile(loc.cmd[0], [...loc.cmd.slice(1), 'debug', 'models'],
      { env: { ...process.env, ...loc.env }, timeout: 20000, maxBuffer: 16 << 20, windowsHide: true },
      (err, stdout) => {
        try {
          const all = JSON.parse(stdout).models.filter((m) => m.visibility === 'list');
          const efforts = new Set();
          all.forEach((m) => (m.supported_reasoning_levels || []).forEach((e) => efforts.add(e.effort)));
          resolve({ models: all.map((m) => ({ id: m.slug, label: m.display_name || m.slug })), efforts: [...efforts] });
        } catch (_) { resolve(null); }
      });
  });
}
async function listOllamaModels() {
  try {
    const r = await fetch(`${OLLAMA}/api/tags`);
    // With the lock on, models that run on Ollama's own servers are left out, as the engine does.
    return (await r.json()).models.filter((m) => !settings.data.localOnly || !(m.remote_host || /cloud$/i.test(m.name)))
      .map((m) => ({ id: m.name, label: m.name }));
  } catch (_) { return []; }
}
ipcMain.handle('ai:models', async (_e, fresh) => {
  if (modelCache && !fresh && Date.now() - modelCache.at < 10 * 60 * 1000) return modelCache.data;
  const gpt = await listChatgptModels();
  const data = {
    'claude-code': {
      models: [{ id: 'fable', label: 'Fable (most capable)' }, { id: 'opus', label: 'Opus' },
        { id: 'sonnet', label: 'Sonnet (fast, good)' }, { id: 'haiku', label: 'Haiku (fastest)' }],
      efforts: effortList(['low', 'medium', 'high', 'xhigh', 'max']),
    },
    chatgpt: {
      models: gpt ? gpt.models : [],
      efforts: effortList(gpt ? gpt.efforts : ['low', 'medium', 'high', 'xhigh']),
    },
    gemini: {
      models: [{ id: 'auto', label: 'Auto (Gemini picks)' }, { id: 'pro', label: 'Pro (best)' },
        { id: 'flash', label: 'Flash (faster)' }, { id: 'flash-lite', label: 'Flash Lite (fastest)' }],
      efforts: [],
    },
    ollama: {
      models: await listOllamaModels(),
      efforts: [{ id: 'on', label: 'Thinking on (better, slower)' }, { id: 'off', label: 'Thinking off (faster)' }],
    },
    'anthropic-api': {
      models: [{ id: 'claude-fable-5-2', label: 'Fable 5.2 (most capable)' }, { id: 'claude-opus-5-6', label: 'Opus 5.6' },
        { id: 'claude-sonnet-5-6', label: 'Sonnet 5.6' },
        { id: 'claude-opus-5-5', label: 'Opus 5.5' }, { id: 'claude-sonnet-5-5', label: 'Sonnet 5.5' }, { id: 'claude-haiku-5-5', label: 'Haiku 5.5 (cheapest)' }],
      efforts: effortList(['low', 'medium', 'high', 'max']),
    },
  };
  modelCache = { at: Date.now(), data };
  return data;
});
ipcMain.handle('ai:cancel', (_e, name) => { tools.cancel(name); return true; });
ipcMain.handle('open:external', (_e, url) => { if (/^https:\/\//.test(url)) shell.openExternal(url); return true; });

// Several parts of the window ask at once. They share one check.
let doctorRun = null;
ipcMain.handle('engine:doctor', () => {
  if (!doctorRun) {
    doctorRun = (async () => {
      try {
        await engine.prepare();
        return { ok: true, report: await engine.doctor() };
      } catch (e) {
        return { ok: false, error: e.message, code: e.code };
      }
    })().finally(() => { setTimeout(() => { doctorRun = null; }, 300); });
  }
  return doctorRun;
});

ipcMain.handle('sources:list', async () => {
  const opts = { types: ['screen', 'window'], thumbnailSize: { width: 320, height: 180 } };
  let sources;
  try {
    sources = await desktopCapturer.getSources(opts);
  } catch (e) {
    // The Mac sometimes refuses the first ask right after the permission changed.
    await new Promise((r) => setTimeout(r, 1500));
    sources = await desktopCapturer.getSources(opts);
  }
  return sources
    .filter((s) => !/Lecture Notes Converter/.test(s.name))
    .map((s) => ({ id: s.id, name: s.name, kind: s.id.startsWith('screen') ? 'screen' : 'window', thumb: s.thumbnail.toDataURL() }));
});
ipcMain.handle('sources:choose', (_e, id) => { chosenSourceId = id; return true; });

ipcMain.handle('rec:start', (_e, { title, kinds }) => {
  const dir = store.startRecording(title, kinds);
  recWarned = false;
  // About 1 GB is needed for each hour of recording.
  try {
    const st = fs.statfsSync(dir);
    const freeGb = (st.bavail * st.bsize) / 1e9;
    if (freeGb < 3) {
      send('app:toast', `Only ${freeGb.toFixed(1)} GB of disk space is free. A recording uses about 1 GB per hour.`);
    }
  } catch (_) { /* not available on this system */ }
  registerHotkeys();
  blockerId = powerSaveBlocker.start('prevent-app-suspension');
  micOnState = false;
  pausedState = false;
  setTrayRecording(true);
  if (!process.env.LNC_NO_MINIBAR) openMiniBar();
  return { dir };
});
let recWarned = false;
ipcMain.handle('rec:chunk', (_e, kind, buf) => {
  const ok = store.writeChunk(kind, buf);
  if (!ok && store.rec && store.rec.error && !recWarned) {
    recWarned = true;
    const msg = `The recording could not be saved any more (${store.rec.error}). Free some disk space. `
      + 'What was recorded so far is kept. Press Stop and make notes.';
    send('app:toast', msg);
    notify('Recording problem', msg);
  }
  return ok;
});
ipcMain.handle('rec:stop', async (_e, info) => {
  unregisterHotkeys();
  if (blockerId !== null) { powerSaveBlocker.stop(blockerId); blockerId = null; }
  closeMiniBar();
  setTrayRecording(false);
  return store.stopRecording(info || {});
});
ipcMain.handle('rec:doubts', (_e, list) => store.saveDoubts(list));
ipcMain.handle('rec:abort', () => { unregisterHotkeys(); store.abortRecording(); closeMiniBar(); setTrayRecording(false); return true; });
// The mini bar asks the main window to act (the recorder lives there).
ipcMain.on('mini:action', (_e, action) => {
  if (['mic', 'bookmark', 'pause', 'stop', 'mic-on', 'mic-off'].includes(action)) send('hotkey', action);
  if (action === 'show' && win) { win.show(); win.focus(); }
});
ipcMain.on('mini:question', (_e, q) => send('bar:question', q));
ipcMain.on('mini:ask-open', (_e, open) => {
  if (!miniBar || miniBar.isDestroyed()) return;
  barShows.ask = Boolean(open);
  layoutBar();
  // Give the keyboard back to the meeting window. A Mac panel never took the app's focus.
  if (!open && process.platform !== 'darwin') miniBar.blur();
});
// The main window reports recording state; the mini bar and tray follow it.
ipcMain.on('rec:state', (_e, st) => {
  const changed = Boolean(st.micOn) !== micOnState || Boolean(st.paused) !== pausedState;
  micOnState = Boolean(st.micOn);
  pausedState = Boolean(st.paused);
  barShows.quiet = Boolean(st.quiet);
  layoutBar();
  if (miniBar && !miniBar.isDestroyed()) miniBar.webContents.send('rec:state', st);
  if (changed && store && store.rec) setTrayRecording(true);
});

ipcMain.handle('notes:make', async (_e, { inputs, title, slides, check }) => {
  try {
    const result = await makeNotes(inputs, title, Boolean(slides), Boolean(check));
    // A recording remembers that its notes were made, for the "My notes" list.
    for (const input of inputs) store.markNotesMade(input, result && result.outDir);
    return { ok: true, result };
  } catch (e) {
    return { ok: false, error: e.message, code: e.code };
  }
});
ipcMain.handle('notes:remake', async (_e, folder) => {
  try {
    send('engine:event', { type: 'step', message: 'Writing the notes again', percent: 0 });
    await engine.prepare();
    const done = await engine.rebuild(folder, (ev) => send('engine:event', ev));
    const pdf = await makePdf(folder);
    return { ok: true, result: { ...done, ...outputs(done, folder), pdf } };
  } catch (e) {
    return { ok: false, error: e.message, code: e.code };
  }
});
ipcMain.handle('notes:slides', async (_e, folder) => {
  try {
    await refreshProxy();
    await engine.prepare();
    const done = await engine.slides(folder, (ev) => send('engine:event', ev));
    const deck = path.join(folder, done.deck);
    notify('Your slides are ready', done.title || 'Lecture slides');
    return { ok: true, result: { title: done.title, outDir: folder, deck, deckSlides: done.deck_slides, deckAi: done.deck_ai } };
  } catch (e) {
    return { ok: false, error: e.message, code: e.code };
  }
});
ipcMain.handle('notes:quiz', async (_e, folder, format) => {
  try {
    await engine.prepare();
    const r = await engine.quiz(folder, format);
    return r.type === 'quiz' ? { ok: true, file: path.join(folder, r.file) } : { ok: false, error: r.message };
  } catch (e) {
    return { ok: false, error: e.message };
  }
});
ipcMain.handle('course:list', () => store.courses());
ipcMain.handle('course:save', (_e, course) => {
  try { return { ok: true, folder: store.saveCourse(course || {}) }; } catch (e) { return { ok: false, error: e.message }; }
});
ipcMain.handle('course:make', async (_e, folder) => {
  try {
    const course = store.courses().find((c) => c.folder === folder);
    if (!course || !course.lectures.length) throw new Error('This course has no lectures any more. Press Edit to choose some.');
    await refreshProxy();
    await engine.prepare();
    const done = await engine.course(course.title, course.lectures.map((l) => l.folder), folder, (ev) => send('engine:event', ev));
    const pdf = await makePdf(folder);
    notify('Your course guide is ready', course.title);
    return { ok: true, result: { ...done, ...outputs(done, folder), pdf } };
  } catch (e) {
    return { ok: false, error: e.message, code: e.code };
  }
});
ipcMain.handle('notes:ask', async (_e, folder, question) => {
  try {
    await engine.prepare();
    return await engine.ask(folder, question);
  } catch (e) {
    return { type: 'error', message: e.message };
  }
});
// The summary and the cheatsheet are made the first time they are asked for, then kept.
const SHEETS = ['summary', 'cheatsheet'];
const sheetJobs = new Map();
async function makeSheet(folder, kind) {
  const ready = store.sheetPdf(folder, kind);
  if (ready) return { ok: true, pdf: ready };
  try {
    await refreshProxy();
    await engine.prepare();
    const r = await engine.sheet(folder, kind);
    if (r.type !== 'sheet') return { ok: false, error: r.message || 'It could not be made. Try again.' };
    const pdf = path.join(folder, `${kind}.pdf`);
    await htmlToPdf(path.join(folder, r.html), pdf, { maxPages: r.max_pages });
    return { ok: true, pdf };
  } catch (e) {
    return { ok: false, error: e.message };
  }
}
ipcMain.handle('notes:sheet', (_e, folder, kind) => {
  if (!SHEETS.includes(kind)) return { ok: false, error: 'Unknown sheet' };
  // Pressing the button twice waits for the same job.
  const key = `${kind}:${folder}`;
  if (!sheetJobs.has(key)) sheetJobs.set(key, makeSheet(folder, kind).finally(() => sheetJobs.delete(key)));
  return sheetJobs.get(key);
});
ipcMain.handle('notes:open', (_e, folder) => Boolean(openViewer(path.join(folder, 'notes.html'), folder)));
ipcMain.handle('sample:open', () => Boolean(openViewer(path.join(__dirname, 'src', 'sample', 'notes.html'))));
ipcMain.handle('viewer:moments', (e) => {
  const v = viewers.get(e.sender.id);
  const m = v && v.folder ? readMoments(v.folder) : null;
  return {
    // The sample sits inside the app's own archive, which a browser cannot read.
    browser: Boolean(v && v.folder),
    moments: m && { topics: m.topics || {}, slides: m.slides || {}, questions: m.questions || {}, web: Boolean(m.media.url) },
  };
});
ipcMain.handle('viewer:sound', async (e) => {
  const v = viewers.get(e.sender.id);
  const m = v && v.folder ? readMoments(v.folder) : null;
  if (!m || !m.media.path) return { ok: false, error: 'There is no recording for these notes.' };
  try {
    return { ok: true, url: pathToFileURL(await playable(v.folder, m.media)).href };
  } catch (err) {
    return { ok: false, error: err.message };
  }
});
ipcMain.handle('viewer:web', (e, seconds) => {
  const v = viewers.get(e.sender.id);
  const m = v && v.folder ? readMoments(v.folder) : null;
  const url = m && webAt(m.media.url, Number(seconds) || 0);
  if (url) shell.openExternal(url);
  return Boolean(url);
});
ipcMain.handle('viewer:browser', (e) => {
  const v = viewers.get(e.sender.id);
  return v && v.folder ? shell.openPath(v.file) : false;
});
ipcMain.handle('recordings:list', () => store.recordings());
// Removing notes or a recording moves its folder to the Trash (Recycle Bin on
// Windows), so it can still be brought back.
ipcMain.handle('item:remove', async (_e, folder, what) => {
  const check = store.removable(folder);
  if (!check.ok) return { ok: false, error: check.reason };
  const r = await dialog.showMessageBox(win, {
    type: 'warning', buttons: ['Move to Trash', 'Keep'], defaultId: 1, cancelId: 1,
    message: `Remove ${what}?`,
    detail: `"${check.title}" will be moved to the ${process.platform === 'win32' ? 'Recycle Bin' : 'Trash'}. You can bring it back from there.${
      path.basename(path.dirname(folder)) === 'courses' ? ' The notes of its lectures stay in My notes.' : ''}`,
  });
  if (r.response !== 0) return { ok: false, cancelled: true };
  try {
    await shell.trashItem(folder);
    return { ok: true };
  } catch (e) {
    return { ok: false, error: `Could not remove it: ${e.message}` };
  }
});
ipcMain.handle('notes:cancel', () => {
  if (slideCheck) slideCheck.cancel();
  const a = cancelCapture(); const b = engine.cancel(); return a || b;
});
ipcMain.handle('notes:pdfAgain', async (_e, folder) => {
  const pdf = path.join(folder, 'notes.pdf');
  try {
    await htmlToPdf(path.join(folder, 'notes.html'), pdf);
    return pdf;
  } catch (e) {
    return null;
  }
});

ipcMain.handle('library:list', (_e, query) => store.search(query));

ipcMain.handle('file:saveAs', async (_e, src, suggested) => {
  if (!src || !fs.existsSync(src)) return { ok: false, error: 'File not found' };
  const r = await dialog.showSaveDialog(win, {
    defaultPath: path.join(app.getPath('downloads'), suggested || path.basename(src)),
  });
  if (r.canceled || !r.filePath) return { ok: false, canceled: true };
  fs.copyFileSync(src, r.filePath);
  shell.showItemInFolder(r.filePath);
  return { ok: true, path: r.filePath };
});
ipcMain.handle('file:open', (_e, p) => shell.openPath(p));
ipcMain.handle('file:show', (_e, p) => { shell.showItemInFolder(p); return true; });
ipcMain.handle('dialog:pickFiles', async () => {
  const r = await dialog.showOpenDialog(win, { properties: ['openFile', 'multiSelections'] });
  return r.canceled ? [] : r.filePaths;
});
ipcMain.handle('dialog:pickFolder', async () => {
  const r = await dialog.showOpenDialog(win, { properties: ['openDirectory', 'createDirectory'] });
  return r.canceled ? null : r.filePaths[0];
});
ipcMain.handle('dialog:pickPython', async () => {
  const r = await dialog.showOpenDialog(win, { properties: ['openFile'] });
  return r.canceled ? null : r.filePaths[0];
});
ipcMain.handle('open:privacySettings', () => {
  if (process.platform === 'darwin') shell.openExternal('x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture');
  else if (process.platform === 'win32') shell.openExternal('ms-settings:privacy-microphone');
  return true;
});
// On a Mac the app is not signed by Apple, so each new version looks like a new app.
// The old Screen Recording switch can stay on but no longer apply. Clearing it and
// restarting makes the Mac ask again, for this version.
ipcMain.handle('privacy:resetScreen', async () => {
  if (process.platform !== 'darwin') return false;
  const id = 'io.github.rakeshkumarpanda.lecturenotes';
  for (const service of ['ScreenCapture', 'AudioCapture']) {
    await new Promise((r) => execFile('/usr/bin/tccutil', ['reset', service, id], () => r()));
  }
  app.relaunch();
  app.exit(0);
  return true;
});
ipcMain.handle('open:url', (_e, url) => {
  if (/^https:\/\//.test(url)) shell.openExternal(url);
  return true;
});
