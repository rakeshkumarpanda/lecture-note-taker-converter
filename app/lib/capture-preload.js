// Bridge for the hidden window that plays a video link. It only lets the page
// hand recorded pieces and its playing state back to the app.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('lncCapture', {
  chunk: (bytes) => ipcRenderer.send('capture:chunk', bytes),
  status: (st) => ipcRenderer.send('capture:status', st),
});
