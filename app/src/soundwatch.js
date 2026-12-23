// Notices when the meeting sound stops during a recording, so a lecture is not lost
// without anyone knowing. It stays quiet while the recording is paused.
(function (root) {
  const LONG = 90; // seconds without sound before the warning
  const SOUND = 0.02; // levels under this are silence or faint line noise

  class SoundWatch {
    constructor() { this.last = null; }

    // `now` in seconds. Returns how long it has been silent once that is too long, else 0.
    update(level, paused, now) {
      if (this.last === null || paused || level > SOUND) this.last = now;
      const silent = now - this.last;
      return silent >= LONG ? silent : 0;
    }
  }

  if (typeof module !== 'undefined' && module.exports) module.exports = { SoundWatch, LONG };
  else root.SoundWatch = SoundWatch;
})(this);
