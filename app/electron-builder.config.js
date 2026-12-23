// How the installers are built on GitHub. It starts from "build" in package.json and adds
// signing only when the certificates exist, so without them the build is the same as before.
//
//   Mac, signed by Apple's rules:   CSC_LINK, CSC_KEY_PASSWORD and APPLE_API_KEY, APPLE_API_KEY_ID, APPLE_API_ISSUER
//   Windows, signed installer:      WIN_CSC_LINK, WIN_CSC_KEY_PASSWORD
//   Microsoft Store package:        STORE_IDENTITY_NAME, STORE_PUBLISHER, STORE_PUBLISHER_NAME (Microsoft signs it)
//
// docs/SIGNING.md says where each one comes from.
const { build, version } = require('./package.json');

function config(env = process.env, base = build) {
  const has = (...names) => {
    const set = names.filter((n) => String(env[n] || '').trim());
    if (set.length && set.length < names.length) {
      throw new Error(`Signing is half set up. Missing: ${names.filter((n) => !set.includes(n)).join(', ')}`);
    }
    return set.length === names.length;
  };
  const out = { ...base, directories: { ...base.directories, buildResources: 'packaging' }, mac: { ...base.mac }, win: { ...base.win } };

  const apple = has('APPLE_API_KEY', 'APPLE_API_KEY_ID', 'APPLE_API_ISSUER');
  if (has('CSC_LINK', 'CSC_KEY_PASSWORD')) {
    delete out.mac.identity;                 // was "-", which means no real signature
    Object.assign(out.mac, { hardenedRuntime: true, notarize: apple,
      entitlements: 'packaging/entitlements.mac.plist', entitlementsInherit: 'packaging/entitlements.mac.plist' });
  } else if (apple) throw new Error('Apple can only check an app that is signed. CSC_LINK is missing.');
  has('WIN_CSC_LINK', 'WIN_CSC_KEY_PASSWORD'); // electron-builder signs by itself when these exist

  if (env.BUILD_STORE_PACKAGE) {
    const real = has('STORE_IDENTITY_NAME', 'STORE_PUBLISHER', 'STORE_PUBLISHER_NAME');
    if (real && version.startsWith('0.')) throw new Error('The Microsoft Store only takes version 1.0.0 or higher.');
    out.win.target = [{ target: 'appx' }];
    out.appx = {
      applicationId: 'LectureNotesConverter',
      // Without a Store account this is a test package that shows the build works. It cannot be installed by users.
      identityName: real ? env.STORE_IDENTITY_NAME : 'LectureNotesConverter.Test',
      publisher: real ? env.STORE_PUBLISHER : 'CN=Test',
      publisherDisplayName: real ? env.STORE_PUBLISHER_NAME : 'Test',
      displayName: base.productName,
      backgroundColor: 'transparent',
      capabilities: ['runFullTrust', 'internetClient', 'microphone'],
    };
  }
  return out;
}

module.exports = () => config();
module.exports.config = config;          // for the tests
