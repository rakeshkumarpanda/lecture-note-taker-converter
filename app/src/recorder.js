// Records three separate files while a call runs:
//   screen.webm  - the chosen screen or window, 5 frames a second (for slides)
//   meeting.webm - the computer's sound (the meeting), never the mic
//   mic.webm     - your mic, silent unless you switch it on with the hotkey
// Keeping them apart lets the notes label "Me" and "Meeting" and drop side talk.
/* global api */
(function () {
  function pickMime(list) {
    return list.find((m) => window.MediaRecorder && MediaRecorder.isTypeSupported(m)) || '';
  }

  class LectureRecorder {
    constructor({ onLevel } = {}) {
      this.onLevel = onLevel || (() => {});
      this.recorders = {};
      this.streams = [];
      this.pending = new Set();
      this.micGain = null;
      this.micOn = false;
      this.ctx = null;
      this.startedAt = 0;
      this.pausedAt = null; // when the current pause began, or null while recording
      this.pausedMs = 0; // all finished pauses together
      this.meterTimer = null;
      this.hasMeetingAudio = false;
    }

    _record(kind, stream, mimeList, bits) {
      const mimeType = pickMime(mimeList);
      const rec = new MediaRecorder(stream, { mimeType, ...(bits || {}) });
      rec.ondataavailable = (e) => {
        if (!e.data || !e.data.size) return;
        const job = e.data.arrayBuffer().then((buf) => api.writeChunk(kind, buf));
        this.pending.add(job);
        job.finally(() => this.pending.delete(job));
      };
      rec.start(4000); // a chunk every 4 s reaches the disk, so a crash loses little
      this.recorders[kind] = rec;
    }

    _analyser(stream) {
      const src = this.ctx.createMediaStreamSource(stream);
      const an = this.ctx.createAnalyser();
      an.fftSize = 512;
      src.connect(an);
      return an;
    }

    async start({ title, sourceId, micMode }) {
      await api.chooseSource(sourceId);
      const display = await navigator.mediaDevices.getDisplayMedia({
        video: { frameRate: { ideal: 5, max: 10 } },
        audio: true,
      });
      this.streams.push(display);
      const video = display.getVideoTracks()[0];
      const meetingTracks = display.getAudioTracks().filter((t) => t.readyState === 'live');
      this.hasMeetingAudio = meetingTracks.length > 0;
      this.ctx = new AudioContext();

      const kinds = ['screen'];
      if (this.hasMeetingAudio) kinds.push('meeting');

      let micStream = null;
      if (micMode !== 'off') {
        try {
          micStream = await navigator.mediaDevices.getUserMedia({
            audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
          });
          this.streams.push(micStream);
          kinds.push('mic');
        } catch (e) {
          console.warn('Mic not available', e);
        }
      }

      await api.startRecording(title, kinds);
      this.startedAt = performance.now();

      this._record('screen', new MediaStream([video]), ['video/webm;codecs=vp9', 'video/webm;codecs=vp8', 'video/webm'],
        { videoBitsPerSecond: 900000 });

      let meetingAn = null;
      if (this.hasMeetingAudio) {
        const s = new MediaStream(meetingTracks);
        this._record('meeting', s, ['audio/webm;codecs=opus', 'audio/webm'], { audioBitsPerSecond: 64000 });
        meetingAn = this._analyser(s);
      }

      let micAn = null;
      if (micStream) {
        const src = this.ctx.createMediaStreamSource(micStream);
        this.micGain = this.ctx.createGain();
        this.micOn = micMode === 'always';
        // Automatic mode records the mic all the time. The engine later keeps only
        // what you said to the meeting (see engine/lecturenotes/voice.py).
        this.auto = micMode === 'auto';
        this.micGain.gain.value = this.micOn || this.auto ? 1 : 0;
        const dest = this.ctx.createMediaStreamDestination();
        src.connect(this.micGain).connect(dest);
        this._record('mic', dest.stream, ['audio/webm;codecs=opus', 'audio/webm'], { audioBitsPerSecond: 48000 });
        micAn = this.ctx.createAnalyser();
        micAn.fftSize = 512;
        this.micGain.connect(micAn);
        this.micUsed = this.micOn || this.auto;
      }

      // Stop cleanly if the user ends screen sharing from the system bar.
      video.addEventListener('ended', () => { if (this.onEnded) this.onEnded(); });

      const level = (an) => {
        if (!an) return 0;
        const buf = new Uint8Array(an.fftSize);
        an.getByteTimeDomainData(buf);
        let peak = 0;
        for (const v of buf) peak = Math.max(peak, Math.abs(v - 128));
        return Math.min(1, peak / 64);
      };
      this.meterTimer = setInterval(() => {
        if (this.paused) this.onLevel(0, 0);
        else this.onLevel(level(meetingAn), level(micAn));
      }, 150);
      return { hasMeetingAudio: this.hasMeetingAudio, hasMic: Boolean(micStream) };
    }

    // Seconds recorded so far. Pauses do not count, so this always matches the
    // position in the saved files. Marks, questions and voice spans rely on it.
    elapsed() {
      if (!this.startedAt) return 0;
      const now = this.pausedAt === null ? performance.now() : this.pausedAt;
      return (now - this.startedAt - this.pausedMs) / 1000;
    }

    get paused() { return this.pausedAt !== null; }

    // All files pause and resume together, so they stay in line with each other.
    setPaused(on) {
      if (!this.startedAt || on === this.paused) return;
      const live = Object.values(this.recorders).filter((r) => r.state !== 'inactive');
      if (on) {
        for (const r of live) r.pause();
        this.pausedAt = performance.now();
        // Save what is still in memory, so a crash during a long break loses nothing.
        for (const r of live) r.requestData();
      } else {
        for (const r of live) r.resume();
        this.pausedMs += performance.now() - this.pausedAt;
        this.pausedAt = null;
        this._refreshScreen();
      }
    }

    // The system may send a picture only when the screen changes. A slide that
    // changed during the break and then stays still would be missed. Showing the
    // screen in one more place makes the browser send the current picture again.
    _refreshScreen() {
      const track = this.streams[0].getVideoTracks()[0];
      if (!track || track.readyState !== 'live') return;
      const copy = track.clone();
      const view = document.createElement('video');
      view.muted = true;
      view.srcObject = new MediaStream([copy]);
      setTimeout(() => { view.srcObject = null; copy.stop(); }, 1000);
    }

    setMic(on) {
      if (!this.micGain) return false;
      this.micOn = on;
      if (on) this.micUsed = true;
      this.micGain.gain.setTargetAtTime(on || this.auto ? 1 : 0, this.ctx.currentTime, 0.03);
      return true;
    }

    async stop() {
      clearInterval(this.meterTimer);
      const stops = Object.values(this.recorders).map((r) => new Promise((res) => {
        if (r.state === 'inactive') return res();
        r.addEventListener('stop', res, { once: true });
        r.stop();
      }));
      await Promise.all(stops);
      // let the last ondataavailable callbacks reach the disk
      await new Promise((r) => setTimeout(r, 50));
      await Promise.all([...this.pending]);
      for (const s of this.streams) s.getTracks().forEach((t) => t.stop());
      if (this.ctx) await this.ctx.close().catch(() => {});
      this.recorders = {};
      this.streams = [];
    }
  }

  window.LectureRecorder = LectureRecorder;
})();
