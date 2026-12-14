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
};
