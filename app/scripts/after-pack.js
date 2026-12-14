// electron-builder leaves out folders named node_modules when it copies extra
// files, but npm needs its own node_modules to run. So npm is copied here, after
// packing and before signing, into <resources>/npm.
const fs = require('fs');
const path = require('path');

exports.default = async function afterPack(ctx) {
  const resources = ctx.electronPlatformName === 'darwin'
    ? path.join(ctx.appOutDir, `${ctx.packager.appInfo.productFilename}.app`, 'Contents', 'Resources')
    : path.join(ctx.appOutDir, 'resources');
  const src = path.join(__dirname, '..', 'node_modules', 'npm');
  const dest = path.join(resources, 'npm');
  fs.rmSync(dest, { recursive: true, force: true });
  fs.cpSync(src, dest, { recursive: true, dereference: true });
  if (!fs.existsSync(path.join(dest, 'node_modules', 'graceful-fs'))) throw new Error('npm copy is incomplete');
  // macOS signing refuses links that point outside the app, and some do after
  // copying. Real copies of the files are put in their place.
  // (The engine is left alone: on Mac it ships as an archive, see lib/engine.js.)
  replaceLinks(dest);
};

function replaceLinks(dir) {
  if (!fs.existsSync(dir)) return;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, entry.name);
    if (entry.isSymbolicLink()) {
      let real;
      try { real = fs.realpathSync(p); } catch (_) { fs.unlinkSync(p); continue; }
      fs.unlinkSync(p);
      fs.cpSync(real, p, { recursive: true, dereference: true });
      if (fs.statSync(p).isDirectory()) replaceLinks(p);
    } else if (entry.isDirectory()) {
      replaceLinks(p);
    }
  }
}
