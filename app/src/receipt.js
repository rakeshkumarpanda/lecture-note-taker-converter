// The receipt shown when notes are ready: what was recorded and what the notes cover.
(function (root) {
  const clock = (s) => {
    s = Math.floor(s);
    const h = Math.floor(s / 3600), p = (n) => String(n).padStart(2, '0');
    return h ? `${h}:${p(Math.floor(s / 60) % 60)}:${p(s % 60)}` : `${p(Math.floor(s / 60))}:${p(s % 60)}`;
  };
  const length = (s) => (s < 60 ? `${Math.round(s)} seconds` : `${Math.round(s / 60)} minute${Math.round(s / 60) === 1 ? '' : 's'}`);

  // Returns lines of { text, bad }. `bad` marks what the user may want to look at.
  function receiptLines(r) {
    if (!r) return [];
    const out = [{ text: `Recorded: ${length(r.recorded)}. Speech in the notes covers ${length(r.covered)}.`, bad: false }];
    for (const name of r.no_speech || []) out.push({ text: `No speech was found in ${name}.`, bad: true });
    // A recording without any speech is one long gap, which the line above already says.
    const gaps = (r.no_speech || []).length ? [] : r.gaps || [];
    for (const g of gaps.slice(0, 5)) {
      out.push({ text: `No speech from ${clock(g.start)} to ${clock(g.end)}${g.name ? ` in ${g.name}` : ''}.`, bad: g.end - g.start >= 300 });
    }
    if (gaps.length > 5) out.push({ text: `${gaps.length - 5} more quiet stretches.`, bad: false });
    const failed = r.failed_parts || [];
    if (failed.length) {
      out.push({ text: `The AI did not write part${failed.length === 1 ? '' : 's'} ${failed.join(', ')} of ${r.parts}. Press Remake in My notes to write only what is missing.`, bad: true });
    }
    return out;
  }

  if (typeof module !== 'undefined' && module.exports) module.exports = { receiptLines };
  else root.receiptLines = receiptLines;
})(this);
