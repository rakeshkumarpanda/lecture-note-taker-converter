// Last fallback for a video link that cannot be downloaded: play the page in a
// hidden, muted window and record the video element itself (picture and sound),
// the same way a person would watch it. It runs in real time.
const { BrowserWindow, ipcMain } = require('electron');
const fs = require('fs');
const path = require('path');

// Runs inside the video page. Finds the main <video>, plays it from the start,
// records it with MediaRecorder and pauses the recording while an advert shows.
const PAGE_SCRIPT = `(async () => {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const send = (st) => window.lncCapture.status(st);
  // Accept a cookie or consent screen if one blocks the video.
  for (const b of document.querySelectorAll('button, tp-yt-paper-button')) {
    if (/^(accept all|i agree|agree|accept)$/i.test((b.innerText || '').trim())) { b.click(); break; }
  }
  let v = null;
  for (let i = 0; i < 90 && !v; i++) {
    const all = [...document.querySelectorAll('video')].filter((x) => x.readyState > 0 || x.src);
    v = all.sort((a, b) => (b.videoWidth * b.videoHeight) - (a.videoWidth * a.videoHeight))[0] || null;
    if (!v) await wait(500);
  }
  if (!v) return send({ error: 'No video was found on the page.' });
  const player = document.querySelector('.html5-video-player');
  const isAd = () => Boolean(player && player.classList.contains('ad-showing'));
  for (let i = 0; i < 120 && isAd(); i++) {
    const skip = document.querySelector('.ytp-skip-ad-button, .ytp-ad-skip-button, .ytp-ad-skip-button-modern');
    if (skip) skip.click();
    await wait(1000);
  }
  try { v.currentTime = 0; } catch (_) {}
  v.playbackRate = __RATE__;
  try { await v.play(); } catch (e) { return send({ error: 'The video would not start: ' + e.message }); }
  const stream = v.captureStream();
  const type = ['video/webm;codecs=vp9,opus', 'video/webm;codecs=vp8,opus', 'video/webm'].find((t) => MediaRecorder.isTypeSupported(t));
  const rec = new MediaRecorder(stream, { mimeType: type, videoBitsPerSecond: 1500000 });
  rec.ondataavailable = async (e) => { if (e.data && e.data.size) window.lncCapture.chunk(new Uint8Array(await e.data.arrayBuffer())); };
  rec.onstop = () => setTimeout(() => send({ done: true }), 1500);
  rec.start(4000);
  let stuck = 0, lastT = -1;
  const timer = setInterval(() => {
    const ad = isAd();
    if (ad) {
      const skip = document.querySelector('.ytp-skip-ad-button, .ytp-ad-skip-button, .ytp-ad-skip-button-modern');
      if (skip) skip.click();
      if (rec.state === 'recording') rec.pause();
    } else if (rec.state === 'paused') rec.resume();
    if (!ad && v.paused && !v.ended) v.play().catch(() => {});
    if (!ad && v.playbackRate !== __RATE__) v.playbackRate = __RATE__;
    stuck = (!ad && Math.abs(v.currentTime - lastT) < 0.01) ? stuck + 1 : 0;
    lastT = v.currentTime;
    send({ t: v.currentTime, d: v.duration, ad, title: document.title });
    if ((v.ended && !ad) || stuck > 120) {
      clearInterval(timer);
      if (rec.state !== 'inactive') rec.stop();
      if (stuck > 120) send({ warning: 'The video stopped playing for 2 minutes, so recording ended early.' });
    }
  }, 1000);
})();`;

let current = null;

function captureLink(url, outFile, { onProgress = () => {}, rate = 1 } = {}) {
  if (current) return Promise.reject(new Error('A video is already being played in the background.'));
  return new Promise((resolve, reject) => {
    const out = fs.createWriteStream(outFile);
    let bytes = 0;
    let lastStatus = {};
    const win = new BrowserWindow({
      show: false,
      width: 1280,
      height: 720,
      webPreferences: {
        preload: path.join(__dirname, 'capture-preload.js'),
        contextIsolation: true,
        sandbox: false,
        backgroundThrottling: false,
        autoplayPolicy: 'no-user-gesture-required',
        partition: 'persist:video-playback',
      },
    });
    win.webContents.setAudioMuted(true);
    const finish = (err) => {
      if (!current) return;
      clearTimeout(limit);
      ipcMain.removeListener('capture:chunk', onChunk);
      ipcMain.removeListener('capture:status', onStatus);
      current = null;
      if (!win.isDestroyed()) win.destroy();
      out.end(() => {
        if (err) return reject(err);
        if (bytes < 50 * 1024) return reject(new Error('Playing the video in the background recorded nothing.'));
        resolve({ file: outFile, title: lastStatus.title || '', seconds: lastStatus.t || 0 });
      });
    };
    const mine = (e) => !win.isDestroyed() && e.sender === win.webContents;
    const onChunk = (e, buf) => { if (mine(e)) { bytes += buf.length; out.write(Buffer.from(buf)); } };
    const onStatus = (e, st) => {
      if (!mine(e)) return;
      if (st.error) return finish(new Error(st.error));
      if (st.warning) onProgress({ warning: st.warning });
      if (st.done) return finish();
      lastStatus = st;
      onProgress(st);
    };
    ipcMain.on('capture:chunk', onChunk);
    ipcMain.on('capture:status', onStatus);
    // Never more than 6 hours, so a stuck page cannot run forever.
    const limit = setTimeout(() => finish(), 6 * 60 * 60 * 1000);
    current = { cancel: () => finish(new Error('Cancelled')) };
    win.webContents.on('did-fail-load', (_e, code, desc, failedUrl, isMain) => {
      if (isMain) finish(new Error(`The video page did not open (${desc}).`));
    });
    win.webContents.on('render-process-gone', () => finish(new Error('The background video window stopped.')));
    win.webContents.once('did-finish-load', () => {
      win.webContents.executeJavaScript(PAGE_SCRIPT.replace(/__RATE__/g, String(rate))).catch((e) => finish(e));
    });
    win.loadURL(url).catch(() => {});
  });
}

function cancelCapture() {
  if (current) { current.cancel(); return true; }
  return false;
}

module.exports = { captureLink, cancelCapture, PAGE_SCRIPT };
