// Lecture Notes Converter: Electron main process.
const {
  app, BrowserWindow, ipcMain, desktopCapturer, session, dialog, shell, globalShortcut,
  powerSaveBlocker, safeStorage, systemPreferences, Notification, Tray, Menu, nativeImage,
} = require('electron');
const fs = require('fs');
const path = require('path');

const { Settings } = require('./lib/settings');
const { Engine } = require('./lib/engine');
const { Store } = require('./lib/store');
const { htmlToPdf } = require('./lib/pdf');

const HOTKEYS = { mic: 'CommandOrControl+Shift+M', bookmark: 'CommandOrControl+Shift+B' };

let win = null;
let tray = null;
let settings;
let engine;
let store;
let chosenSourceId = null;
let blockerId = null;

// ------------------------------------------------------------ command line mode
// electron . --render-pdf notes.html notes.pdf   (used by tests and power users)
const cliIndex = process.argv.indexOf('--render-pdf');
if (cliIndex > 0) {
  app.disableHardwareAcceleration();
  app.whenReady().then(async () => {
    const [html, pdf] = process.argv.slice(cliIndex + 1);
    try {
      await htmlToPdf(path.resolve(html), path.resolve(pdf));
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
}

function unregisterHotkeys() {
  globalShortcut.unregister(HOTKEYS.mic);
  globalShortcut.unregister(HOTKEYS.bookmark);
}

let micOnState = false;
let miniBar = null;

function setTrayRecording(on) {
  if (!tray) return;
  tray.setToolTip(on ? `Lecture Notes: recording${micOnState ? ', your voice is captured' : ''}` : 'Lecture Notes');
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: on ? 'Recording…' : 'Not recording', enabled: false },
    { label: 'Show window', click: () => { if (win) { win.show(); win.focus(); } } },
    ...(on ? [
      { label: 'Capture my voice (Ctrl/Cmd+Shift+M)', type: 'checkbox', checked: micOnState, click: () => send('hotkey', 'mic') },
      { label: 'Mark this moment (Ctrl/Cmd+Shift+B)', click: () => send('hotkey', 'bookmark') },
      { label: 'Stop and make notes', click: () => send('hotkey', 'stop') },
    ] : []),
    { type: 'separator' },
    { label: 'Quit', click: () => app.quit() },
  ]));
}

// A small bar that floats above the meeting window, so the voice switch is
// always one click away without leaving the call.
function openMiniBar() {
  if (miniBar && !miniBar.isDestroyed()) return;
  const { screen } = require('electron');
  const area = screen.getPrimaryDisplay().workArea;
  const width = 430;
  const height = 64;
  miniBar = new BrowserWindow({
    width, height,
    x: Math.round(area.x + (area.width - width) / 2),
    y: area.y + 12,
    frame: false, resizable: false, minimizable: false, maximizable: false, fullscreenable: false,
    alwaysOnTop: true, skipTaskbar: true, transparent: false, hasShadow: true, focusable: true,
    backgroundColor: '#202124',
    title: 'Lecture Notes recording bar',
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

async function makeNotes(inputs, title) {
  const outDir = store.newFolder('notes', title);
  send('engine:event', { type: 'step', message: 'Starting', percent: 0, outDir });
  const done = await engine.run(inputs, outDir, (ev) => send('engine:event', ev));
  send('engine:event', { type: 'step', message: 'Making the PDF', percent: 97 });
  const pdf = path.join(outDir, 'notes.pdf');
  await htmlToPdf(path.join(outDir, 'notes.html'), pdf);
  const result = {
    ...done,
    outDir,
    pdf,
    html: path.join(outDir, 'notes.html'),
    flashcardsPath: done.flashcards ? path.join(outDir, done.flashcards) : null,
  };
  notify('Your notes are ready', done.title || 'Lecture notes');
  return result;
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
    engine = new Engine({ app, settings, vendorDir: vendorDir() });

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
      await js("document.querySelector('#consent').click(); document.querySelector('#rec-title').value = 'Smoke test';");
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
      await wait(2000);
      await js("document.querySelector('#rec-stop').click()");
      for (let i = 0; i < 480; i++) {
        const done = await js("!document.querySelector('#prog-done').classList.contains('hidden') || !document.querySelector('#prog-close').classList.contains('hidden')");
        if (done) break;
        await wait(250);
      }
      await shot('3-done');
      const title = await js("document.querySelector('#prog-title').textContent");
      const step = await js("document.querySelector('#prog-step').textContent");
      const log = await js("Array.from(document.querySelectorAll('#prog-log li')).map(l => l.textContent).join('\\n')");
      console.log(`SMOKE title=${title} step=${step}\n${log}`);
      const lib = store.library();
      let ok = title === 'Your notes are ready' && lib.length && lib[0].pdf && fs.existsSync(lib[0].pdf);
      // Library, recordings list and "Ask about these notes"
      await js("document.querySelector('#prog-close').click(); document.querySelector('[data-tab=library]').click()");
      await wait(1500);
      await shot('4-library');
      const cards = await js("document.querySelectorAll('#library .note-card').length");
      const recs = await js("document.querySelectorAll('#recordings .note-card').length");
      const answer = await js(`api.ask(${JSON.stringify(lib[0] ? lib[0].folder : '')}, 'What is the main idea?')`);
      console.log(`SMOKE library=${cards} recordings=${recs} ask=${answer && answer.type}`);
      const rdir = store.recordings()[0];
      const sess = rdir ? JSON.parse(fs.readFileSync(path.join(rdir.folder, 'session.json'), 'utf8')) : {};
      console.log(`SMOKE voiceSpans=${JSON.stringify(sess.voiceSpans)} files=${Object.keys(sess.files || {})}`);
      ok = ok && cards >= 1 && recs >= 1 && answer && answer.type === 'answer'
        && Array.isArray(sess.voiceSpans) && sess.voiceSpans.length === 1 && sess.voiceSpans[0].end > sess.voiceSpans[0].start
        && Boolean(sess.files && sess.files.mic);
      console.log(ok ? `SMOKE PASS ${lib[0].pdf}` : 'SMOKE FAIL');
      app.exit(ok ? 0 : 1);
    } catch (e) {
      console.error('SMOKE FAIL', e);
      app.exit(1);
    }
  });
}

// ------------------------------------------------------------ IPC
ipcMain.handle('app:info', () => ({
  platform: process.platform,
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
  return v;
});

ipcMain.handle('engine:doctor', () => {
  try {
    return { ok: true, report: engine.doctor() };
  } catch (e) {
    return { ok: false, error: e.message, code: e.code };
  }
});

ipcMain.handle('sources:list', async () => {
  const sources = await desktopCapturer.getSources({ types: ['screen', 'window'], thumbnailSize: { width: 320, height: 180 } });
  return sources
    .filter((s) => !/Lecture Notes Converter/.test(s.name))
    .map((s) => ({ id: s.id, name: s.name, kind: s.id.startsWith('screen') ? 'screen' : 'window', thumb: s.thumbnail.toDataURL() }));
});
ipcMain.handle('sources:choose', (_e, id) => { chosenSourceId = id; return true; });

ipcMain.handle('rec:start', (_e, { title, kinds }) => {
  const dir = store.startRecording(title, kinds);
  registerHotkeys();
  blockerId = powerSaveBlocker.start('prevent-app-suspension');
  micOnState = false;
  setTrayRecording(true);
  if (!process.env.LNC_NO_MINIBAR) openMiniBar();
  return { dir };
});
ipcMain.handle('rec:chunk', (_e, kind, buf) => store.writeChunk(kind, buf));
ipcMain.handle('rec:stop', async (_e, info) => {
  unregisterHotkeys();
  if (blockerId !== null) { powerSaveBlocker.stop(blockerId); blockerId = null; }
  closeMiniBar();
  setTrayRecording(false);
  return store.stopRecording(info || {});
});
ipcMain.handle('rec:abort', () => { unregisterHotkeys(); store.abortRecording(); closeMiniBar(); setTrayRecording(false); return true; });
// The mini bar asks the main window to act (the recorder lives there).
ipcMain.on('mini:action', (_e, action) => {
  if (['mic', 'bookmark', 'stop', 'mic-on', 'mic-off'].includes(action)) send('hotkey', action);
  if (action === 'show' && win) { win.show(); win.focus(); }
});
// The main window reports recording state; the mini bar and tray follow it.
ipcMain.on('rec:state', (_e, st) => {
  const changed = Boolean(st.micOn) !== micOnState;
  micOnState = Boolean(st.micOn);
  if (miniBar && !miniBar.isDestroyed()) miniBar.webContents.send('rec:state', st);
  if (changed && store && store.rec) setTrayRecording(true);
});

ipcMain.handle('notes:make', async (_e, { inputs, title }) => {
  try {
    return { ok: true, result: await makeNotes(inputs, title) };
  } catch (e) {
    return { ok: false, error: e.message, code: e.code };
  }
});
ipcMain.handle('notes:remake', async (_e, folder) => {
  try {
    send('engine:event', { type: 'step', message: 'Writing the notes again', percent: 0 });
    const done = await engine.rebuild(folder, (ev) => send('engine:event', ev));
    const pdf = path.join(folder, 'notes.pdf');
    await htmlToPdf(path.join(folder, 'notes.html'), pdf);
    return { ok: true, result: { ...done, outDir: folder, pdf, html: path.join(folder, 'notes.html'),
      flashcardsPath: done.flashcards ? path.join(folder, done.flashcards) : null } };
  } catch (e) {
    return { ok: false, error: e.message, code: e.code };
  }
});
ipcMain.handle('notes:ask', (_e, folder, question) => engine.ask(folder, question));
ipcMain.handle('recordings:list', () => store.recordings());
ipcMain.handle('notes:cancel', () => engine.cancel());
ipcMain.handle('notes:pdfAgain', async (_e, folder) => {
  const pdf = path.join(folder, 'notes.pdf');
  await htmlToPdf(path.join(folder, 'notes.html'), pdf);
  return pdf;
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
ipcMain.handle('open:url', (_e, url) => {
  if (/^https:\/\//.test(url)) shell.openExternal(url);
  return true;
});
