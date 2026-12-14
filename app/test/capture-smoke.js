// Electron check for the background player: serves a page with a short video,
// plays it in the hidden window, records it, and checks the file has picture and sound.
// Run: electron test/capture-smoke.js   (needs ffmpeg on PATH)
const { app } = require('electron');
const http = require('http');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFileSync } = require('child_process');
const { captureLink } = require('../lib/playback');

app.commandLine.appendSwitch('autoplay-policy', 'no-user-gesture-required');

app.whenReady().then(async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'lnc-cap-'));
  const ff = require('ffmpeg-static') || 'ffmpeg';
  const clip = path.join(dir, 'clip.webm');
  execFileSync(ff, ['-loglevel', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=size=640x360:rate=15:duration=6',
    '-f', 'lavfi', '-i', 'sine=frequency=440:duration=6', '-c:v', 'libvpx', '-c:a', 'libopus', '-shortest', clip]);
  const page = '<!doctype html><title>Test lecture</title><video src="/clip.webm" playsinline></video>';
  const server = http.createServer((req, res) => {
    if (req.url === '/clip.webm') { res.writeHead(200, { 'Content-Type': 'video/webm' }); fs.createReadStream(clip).pipe(res); }
    else { res.writeHead(200, { 'Content-Type': 'text/html' }); res.end(page); }
  }).listen(0, '127.0.0.1');
  await new Promise((r) => server.on('listening', r));
  const url = `http://127.0.0.1:${server.address().port}/watch`;
  const out = path.join(dir, 'played.webm');
  let ticks = 0;
  try {
    const r = await captureLink(url, out, { onProgress: (st) => { if (st.t !== undefined) ticks++; } });
    let info = '';
    try { execFileSync(ff, ['-hide_banner', '-i', out]); } catch (e) { info = String(e.stderr); }
    const hasVideo = /Video:/.test(info);
    const hasAudio = /Audio:/.test(info);
    const size = fs.statSync(out).size;
    console.log(`CAPTURE title="${r.title}" seconds=${Math.round(r.seconds)} bytes=${size} video=${hasVideo} audio=${hasAudio} ticks=${ticks}`);
    if (!hasVideo || !hasAudio || r.seconds < 4) throw new Error('recording incomplete');
    console.log('CAPTURE PASS');
    app.exit(0);
  } catch (e) {
    console.log('CAPTURE FAIL', e.message);
    app.exit(1);
  }
});
