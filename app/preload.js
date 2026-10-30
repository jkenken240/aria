// Safe bridge between the page and the main process.
const { contextBridge, ipcRenderer } = require('electron');

const arg = process.argv.find((a) => a.startsWith('--aria-port='));
const port = arg ? Number(arg.split('=')[1]) : 8765;
const targ = process.argv.find((a) => a.startsWith('--aria-token='));
const token = targ ? targ.split('=')[1] : '';

contextBridge.exposeInMainWorld('aria', {
  apiBase: `http://127.0.0.1:${port}`,
  token,
  openFile: (filters) => ipcRenderer.invoke('open-file', { filters }),
  openFolder: () => ipcRenderer.invoke('open-folder'),
  openPath: (p) => ipcRenderer.invoke('open-path', p),
  showInFolder: (p) => ipcRenderer.invoke('show-in-folder', p),
  openExternal: (u) => ipcRenderer.invoke('open-external', u),
  appInfo: () => ipcRenderer.invoke('app-info'),
  engineStatus: () => ipcRenderer.invoke('engine-status'),
  engineRetry: () => ipcRenderer.invoke('engine-retry'),
  onEngineStatus: (cb) => ipcRenderer.on('engine-status', (_e, s) => cb(s)),
});
