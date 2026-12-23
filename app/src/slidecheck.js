// "Check the slides": before the AI writes, the user can take out bad pictures.
// The notes go on by themselves when nobody answers, so they are never stuck waiting.
/* global api, $, state, fmt, plural, toast, updateJobChip */
const slideCheck = {
  WAIT_MINUTES: 10,
  id: null,
  timer: null,

  open({ id, slides }) {
    this.id = id;
    state.checking = true;
    const box = $('#slide-pick');
    box.replaceChildren(...slides.map((s) => {
      const label = document.createElement('label');
      label.className = 'slide-pick';
      const tick = document.createElement('input');
      tick.type = 'checkbox';
      tick.checked = true;
      tick.value = s.image;
      const img = document.createElement('img');
      img.src = s.thumb;
      img.alt = '';
      const text = document.createElement('span');
      text.textContent = `Slide at ${fmt(s.time)}`;
      label.append(img, tick, text);
      return label;
    }));
    $('#prog-step').textContent = 'Check the slides';
    $('#slide-check').classList.remove('hidden');
    $('#prog-log').classList.add('hidden');
    this.count();
    updateJobChip();
    if ($('#progress').classList.contains('hidden')) toast('The slides are ready to check. Press Check the slides at the top.', 8000);
  },

  // Each change starts the wait again, so it never runs out while someone is choosing.
  count() {
    const boxes = [...document.querySelectorAll('#slide-pick input')];
    const kept = boxes.filter((b) => b.checked).length;
    $('#slide-count').textContent = `${kept} of ${plural(boxes.length, 'slide')} kept`;
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.finish(true), this.WAIT_MINUTES * 60 * 1000);
  },

  finish(answer) {
    if (this.id === null) return;
    const out = [...document.querySelectorAll('#slide-pick input')].filter((b) => !b.checked).map((b) => b.value);
    if (answer) api.slidesChecked(this.id, out);
    this.id = null;
    clearTimeout(this.timer);
    state.checking = false;
    $('#slide-check').classList.add('hidden');
    $('#prog-log').classList.remove('hidden');
    $('#slide-pick').replaceChildren();
    updateJobChip();
  },
};
api.onSlidesCheck((ev) => slideCheck.open(ev));
$('#slide-pick').addEventListener('change', () => slideCheck.count());
$('#slide-go').onclick = () => slideCheck.finish(true);
