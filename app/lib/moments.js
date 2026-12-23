// "Hear this": plays the recording from a moment in the notes. Times come from
// moments.json, which the engine writes from the recording itself.
const fs = require('fs');
const path = require('path');
const { execFile } = require('child_process');
const { ffmpegPath } = require('./engine');

const PLAYS_AS_IS = ['.mp4', '.m4a', '.mp3', '.wav', '.ogg', '.oga', '.opus', '.flac', '.aac'];

function readMoments(folder) {
  try {
    const m = JSON.parse(fs.readFileSync(path.join(folder, 'moments.json'), 'utf8'));
    return m && m.media && (m.media.path || webAt(m.media.url, 0)) ? m : null;
  } catch (_) { return null; }
}

// The page of a web video at a moment, or null for a site that has no such address.
function webAt(url, seconds) {
  let u;
  try { u = new URL(url); } catch (_) { return null; }
  if (u.protocol !== 'https:') return null;
  const t = Math.max(0, Math.floor(seconds));
  const host = u.hostname.replace(/^(www|m)\./, '');
  if (host === 'youtube.com' || host === 'youtu.be') { u.searchParams.set('t', `${t}s`); return u.href; }
  if (host === 'vimeo.com') { u.hash = `t=${t}s`; return u.href; }
  return null;
}

function run(args) {
  return new Promise((resolve, reject) => {
    execFile(ffmpegPath() || 'ffmpeg', ['-hide_banner', '-loglevel', 'error', '-y', ...args], { windowsHide: true, maxBuffer: 1 << 24 },
      (err, _out, stderr) => (err ? reject(new Error(String(stderr || err.message).trim().split('\n').pop())) : resolve()));
  });
}

// Recordings from the app have no index, so a player cannot jump in them. The sound
// is copied once into a small file that has one. The recording itself is not changed.
const jobs = new Map();
function playable(folder, media) {
  if (!fs.existsSync(media.path)) return Promise.reject(new Error('The recording is no longer where it was, so it cannot be played.'));
  const ext = path.extname(media.path).toLowerCase();
  if (PLAYS_AS_IS.includes(ext)) return Promise.resolve(media.path);
  const out = path.join(folder, 'sound.webm');
  if (fs.existsSync(out) && fs.statSync(out).mtimeMs >= fs.statSync(media.path).mtimeMs) return Promise.resolve(out);
  if (!jobs.has(out)) {
    const tmp = path.join(folder, 'sound.part.webm');
    const sound = ['-i', media.path, '-vn', '-map', '0:a:0'];
    const job = (ext === '.webm' ? run([...sound, '-c:a', 'copy', tmp]) : Promise.reject(new Error('not webm')))
      .catch(() => run([...sound, '-c:a', 'libopus', '-b:a', '48k', tmp]))
      .then(() => { fs.renameSync(tmp, out); return out; })
      .finally(() => jobs.delete(out));
    jobs.set(out, job);
  }
  return jobs.get(out);
}

module.exports = { readMoments, webAt, playable };
