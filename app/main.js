// ARIA desktop app — main process.
// Starts the Python engine (FastAPI on localhost) as a sidecar, then opens the window.
const { app, BrowserWindow, ipcMain, dialog, shell } = require('electron');
const { spawn } = require('child_process');
const path = require('path');
const fs = require('fs');
const net = require('net');
const http = require('http');
const crypto = require('crypto');

let engine = null;
let port = 0;
let win = null;
const token = crypto.randomBytes(24).toString('hex'); // per-launch secret shared with the engine

function freePort() {
  return new Promise((resolve, reject) => {
    const s = net.createServer();
    s.unref();
    s.on('error', reject);
    s.listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => resolve(p)); });
  });
}

function engineCommand() {
  if (app.isPackaged) {
    const exe = path.join(process.resourcesPath, 'engine', 'aria-engine.exe');
    return { cmd: exe, args: ['--port', String(port)], cwd: path.dirname(exe) };
  }
  const root = path.resolve(__dirname, '..');
  const py = process.env.ARIA_PYTHON || path.join(root, '.venv', 'Scripts', 'python.exe');
  return { cmd: py, args: ['-m', 'engine.server', '--port', String(port)], cwd: root };
}

function engineEnv() {
  const env = { ...process.env, ARIA_PORT: String(port), ARIA_TOKEN: token, PYTHONUTF8: '1' };
  if (app.isPackaged) {
    const ud = app.getPath('userData');
    env.ARIA_DATA_DIR = env.ARIA_DATA_DIR || path.join(ud, 'data');
    env.ARIA_KNOWLEDGE_DIR = env.ARIA_KNOWLEDGE_DIR || path.join(ud, 'knowledge');
    env.ARIA_REPORTS_DIR = env.ARIA_REPORTS_DIR || path.join(app.getPath('documents'), 'ARIA Reports');
    env.ARIA_ENV_FILE = env.ARIA_ENV_FILE || path.join(ud, '.env');
  }
  return env;
}

function startEngine() {
  const { cmd, args, cwd } = engineCommand();
  const logDir = app.getPath('userData');
  fs.mkdirSync(logDir, { recursive: true });
  const log = fs.createWriteStream(path.join(logDir, 'engine.log'), { flags: 'a' });
  log.write(`\n--- ${new Date().toISOString()} start ${cmd} ${args.join(' ')}\n`);
  engine = spawn(cmd, args, { cwd, env: engineEnv(), windowsHide: true });
  engine.stdout.pipe(log);
  engine.stderr.pipe(log);
  engine.on('exit', (code) => { log.write(`engine exited ${code}\n`); engine = null; });
}

function stopEngine() {
  if (!engine) return;
  try {
    const req = http.request({ host: '127.0.0.1', port, path: '/shutdown', method: 'POST', timeout: 1000, headers: { 'X-ARIA-Token': token } });
    req.on('error', () => {});
    req.end();
  } catch (e) { /* ignore */ }
  const e = engine;
  setTimeout(() => { try { e.kill(); } catch (err) { /* already gone */ } }, 800);
}

function createWindow() {
  win = new BrowserWindow({
    width: 1360, height: 880, minWidth: 980, minHeight: 640,
    title: 'ARIA', backgroundColor: '#0f1b2d', show: false,
    icon: path.join(__dirname, 'build', 'icon.png'),
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true, nodeIntegration: false, sandbox: true,
      additionalArguments: [`--aria-port=${port}`, `--aria-token=${token}`],
    },
  });
  win.removeMenu();
  win.loadFile(path.join(__dirname, 'renderer', 'index.html'));
  win.once('ready-to-show', () => win.show());
}

ipcMain.handle('open-file', async (_e, opts) => {
  const r = await dialog.showOpenDialog(win, { properties: ['openFile'], filters: opts && opts.filters });
  return r.canceled ? null : r.filePaths[0];
});
ipcMain.handle('open-folder', async () => {
  const r = await dialog.showOpenDialog(win, { properties: ['openDirectory'] });
  return r.canceled ? null : r.filePaths[0];
});
ipcMain.handle('open-path', async (_e, p) => shell.openPath(p));
ipcMain.handle('show-in-folder', async (_e, p) => { shell.showItemInFolder(p); return true; });
ipcMain.handle('open-external', async (_e, url) => {
  if (/^https:\/\//.test(url)) await shell.openExternal(url);
  return true;
});
ipcMain.handle('app-info', async () => ({ version: app.getVersion(), packaged: app.isPackaged, userData: app.getPath('userData') }));

const single = app.requestSingleInstanceLock();
if (!single) {
  app.quit();
} else {
  app.on('second-instance', () => { if (win) { if (win.isMinimized()) win.restore(); win.focus(); } });
  app.whenReady().then(async () => {
    port = Number(process.env.ARIA_PORT_FIXED) || await freePort();
    startEngine();
    createWindow();
  });
}
app.on('window-all-closed', () => { stopEngine(); app.quit(); });
app.on('before-quit', stopEngine);
