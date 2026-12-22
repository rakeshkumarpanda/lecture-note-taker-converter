// The only bridge between the page and the main process.
const { contextBridge, ipcRenderer, webUtils } = require('electron');

contextBridge.exposeInMainWorld('api', {
  info: () => ipcRenderer.invoke('app:info'),
  getSettings: () => ipcRenderer.invoke('settings:get'),
  setSettings: (patch) => ipcRenderer.invoke('settings:set', patch),
  doctor: () => ipcRenderer.invoke('engine:doctor'),

  listSources: () => ipcRenderer.invoke('sources:list'),
  chooseSource: (id) => ipcRenderer.invoke('sources:choose', id),

  startRecording: (title, kinds) => ipcRenderer.invoke('rec:start', { title, kinds }),
  writeChunk: (kind, buf) => ipcRenderer.invoke('rec:chunk', kind, buf),
  stopRecording: (info) => ipcRenderer.invoke('rec:stop', info),
  saveDoubts: (list) => ipcRenderer.invoke('rec:doubts', list),
  abortRecording: () => ipcRenderer.invoke('rec:abort'),

  makeNotes: (inputs, title, slides) => ipcRenderer.invoke('notes:make', { inputs, title, slides }),
  makeSlides: (folder) => ipcRenderer.invoke('notes:slides', folder),
  cancelNotes: () => ipcRenderer.invoke('notes:cancel'),
  pdfAgain: (folder) => ipcRenderer.invoke('notes:pdfAgain', folder),
  library: (query) => ipcRenderer.invoke('library:list', query),
  recordings: () => ipcRenderer.invoke('recordings:list'),
  remake: (folder) => ipcRenderer.invoke('notes:remake', folder),
  sheet: (folder, kind) => ipcRenderer.invoke('notes:sheet', folder, kind),
  ask: (folder, q) => ipcRenderer.invoke('notes:ask', folder, q),

  saveAs: (src, name) => ipcRenderer.invoke('file:saveAs', src, name),
  open: (p) => ipcRenderer.invoke('file:open', p),
  show: (p) => ipcRenderer.invoke('file:show', p),
  pickFiles: () => ipcRenderer.invoke('dialog:pickFiles'),
  pickFolder: () => ipcRenderer.invoke('dialog:pickFolder'),
  pickPython: () => ipcRenderer.invoke('dialog:pickPython'),
  openPrivacy: () => ipcRenderer.invoke('open:privacySettings'),
  resetScreenAccess: () => ipcRenderer.invoke('privacy:resetScreen'),
  openUrl: (u) => ipcRenderer.invoke('open:url', u),
  pathOf: (file) => webUtils.getPathForFile(file),

  miniAction: (a) => ipcRenderer.send('mini:action', a),
  miniQuestion: (q) => ipcRenderer.send('mini:question', q),
  miniAskOpen: (open) => ipcRenderer.send('mini:ask-open', open),
  onOpenAsk: (fn) => ipcRenderer.on('mini:open-ask', () => fn()),
  onBarQuestion: (fn) => ipcRenderer.on('bar:question', (_e, q) => fn(q)),
  pushState: (st) => ipcRenderer.send('rec:state', st),
  onRecState: (fn) => ipcRenderer.on('rec:state', (_e, st) => fn(st)),

  aiTools: () => ipcRenderer.invoke('ai:tools'),
  aiInstall: (name) => ipcRenderer.invoke('ai:install', name),
  aiLogin: (name) => ipcRenderer.invoke('ai:login', name),
  aiTest: (name) => ipcRenderer.invoke('ai:test', name),
  removeItem: (folder, what) => ipcRenderer.invoke('item:remove', folder, what),
  aiLoginCode: (name, code) => ipcRenderer.invoke('ai:loginCode', name, code),
  onAiEvent: (fn) => ipcRenderer.on('ai:event', (_e, ev) => fn(ev)),
  aiGeminiWeb: () => ipcRenderer.invoke('ai:geminiWeb'),
  aiGeminiWindow: () => ipcRenderer.invoke('ai:geminiWindow'),
  aiCancel: (name) => ipcRenderer.invoke('ai:cancel', name),
  aiModels: (fresh) => ipcRenderer.invoke('ai:models', fresh),
  onAiLog: (fn) => ipcRenderer.on('ai:log', (_e, ev) => fn(ev)),

  onToast: (fn) => ipcRenderer.on('app:toast', (_e, msg) => fn(msg)),
  onEngine: (fn) => ipcRenderer.on('engine:event', (_e, ev) => fn(ev)),
  onHotkey: (fn) => ipcRenderer.on('hotkey', (_e, k) => fn(k)),
});
