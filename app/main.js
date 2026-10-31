// ARIA desktop app — main process.
// Starts the Python engine (FastAPI on localhost) as a sidecar, then opens the window.
const { app, BrowserWindow, ipcMain, dialog, shell } = require('electron');
const { spawn } = require('child_process');
const path = require('path');
const fs = require('fs');
const net = require('net');
const http = require('http');
const crypto = require('crypto');

// Where ARIA keeps user data (projects, library index, lessons, benchmarks, reports, settings, .env).
// Ken's rule: all user data on E: (the C: drive is almost full). Order: test hook ARIA_USER_DATA_DIR, then ARIA_HOME,
// then E:\ARIAppdata when this PC has an E: drive (installed app only), else Windows' default user folder.
function pickDataRoot() {
  if (process.env.ARIA_USER_DATA_DIR) return process.env.ARIA_USER_DATA_DIR;
  if (process.env.ARIA_HOME) return process.env.ARIA_HOME;
  try { if (app.isPackaged && fs.existsSync('E:\\')) return 'E:\\ARIA\\appdata'; } catch (e) { /* no E: drive */ }
  return null;
}
const DATA_ROOT = pickDataRoot();
if (DATA_ROOT) {
  try { fs.mkdirSync(DATA_ROOT, { recursive: true }); app.setPath('userData', DATA_ROOT); } catch (e) { /* keep the default */ }
}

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
  const env = { ...process.env, ARIA_PORT: String(port), ARIA_TOKEN: token, PYTHONUTF8: '1', OPENBLAS_NUM_THREADS: '1', OMP_NUM_THREADS: '1' };
  if (app.isPackaged) {
    const ud = app.getPath('userData');
    env.ARIA_DATA_DIR = env.ARIA_DATA_DIR || path.join(ud, 'data');
    env.ARIA_KNOWLEDGE_DIR = env.ARIA_KNOWLEDGE_DIR || path.join(ud, 'knowledge');
    env.ARIA_REPORTS_DIR = env.ARIA_REPORTS_DIR || (DATA_ROOT ? path.join(ud, 'Reports') : path.join(app.getPath('documents'), 'ARIA Reports'));
    env.ARIA_ENV_FILE = env.ARIA_ENV_FILE || path.join(ud, '.env');
  }
  return env;
}

let spawns = 0;
let log = null;
function logLine(text) {
  try {
    if (!log) {
      const logDir = app.getPath('userData');
      fs.mkdirSync(logDir, { recursive: true });
      log = fs.createWriteStream(path.join(logDir, 'engine.log'), { flags: 'a' });
    }
    log.write(`${new Date().toISOString()} ${text}\n`);
  } catch (e) { /* logging must never stop the app */ }
}

function startEngine() {
  const { cmd, args: realArgs, cwd } = engineCommand();
  spawns += 1;
  // Test hook: ARIA_TEST_ENGINE_FAIL=n makes the first n engine starts fail at once (bad argument).
  const failN = Number(process.env.ARIA_TEST_ENGINE_FAIL || 0);
  const args = spawns <= failN ? ['--port', 'not-a-port'] : realArgs;
  logLine(`--- start #${spawns} ${cmd} ${args.join(' ')}`);
  const proc = spawn(cmd, args, { cwd, env: engineEnv(), windowsHide: true });
  engine = proc;
  logLine(`pid ${proc.pid}`);
  proc.stdout.on('data', (d) => logLine(`out: ${String(d).trim()}`));
  proc.stderr.on('data', (d) => logLine(`err: ${String(d).trim()}`));
  proc.on('error', (e) => { logLine(`engine could not start: ${e.message}`); if (engine === proc) engine = null; });
  proc.on('exit', (code) => { logLine(`engine exited ${code}`); if (engine === proc) engine = null; });
}

// ------------------------------------------------------------------ engine start-up with wait and retry
// The first start after install can be slow (Windows / antivirus checks the new program), so ARIA waits longer
// then, and retries a few times before it gives up. The page shows the progress ("Starting ARIA engine...").
const MAX_ATTEMPTS = 3;
const RETRY_PAUSE_MS = process.env.ARIA_TEST_ENGINE_FAIL ? [500, 500] : [5000, 15000];
const firstFlag = () => path.join(app.getPath('userData'), 'engine-started-once.txt');
let engineState = { state: 'starting', attempt: 1, max: MAX_ATTEMPTS, firstStart: false, seconds: 0 };
let supervising = false;

function sendStatus() {
  if (win && !win.isDestroyed()) win.webContents.send('engine-status', engineState);
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function healthOnce() {
  return new Promise((resolve) => {
    const req = http.get({ host: '127.0.0.1', port, path: '/health', timeout: 2000 }, (res) => {
      let body = '';
      res.on('data', (c) => { body += c; });
      res.on('end', () => { try { resolve(JSON.parse(body).ok === true); } catch (e) { resolve(false); } });
    });
    req.on('error', () => resolve(false));
    req.on('timeout', () => { req.destroy(); resolve(false); });
  });
}

function killEngine() {
  const e = engine;
  engine = null;
  if (e) { try { e.kill(); } catch (err) { /* already gone */ } }
}

async function superviseEngine() {
  if (supervising) return engineState.state === 'ready';
  supervising = true;
  const first = !fs.existsSync(firstFlag());
  const limit = Number(process.env.ARIA_ENGINE_WAIT_MS) || (first ? 180000 : 60000);
  try {
    for (let attempt = 1; attempt <= MAX_ATTEMPTS; attempt++) {
      if (quitting) return false;
      engineState = { state: 'starting', attempt, max: MAX_ATTEMPTS, firstStart: first, seconds: 0 };
      sendStatus();
      startEngine();
      const t0 = Date.now();
      while (Date.now() - t0 < limit) {
        if (await healthOnce()) {
          engineState = { state: 'ready', attempt, max: MAX_ATTEMPTS, firstStart: first, seconds: Math.round((Date.now() - t0) / 1000) };
          logLine(`engine ready after ${engineState.seconds} s (attempt ${attempt})`);
          try { fs.writeFileSync(firstFlag(), new Date().toISOString()); } catch (e) { /* not important */ }
          sendStatus();
          return true;
        }
        if (!engine || quitting) break; // the engine stopped (or ARIA is closing)
        engineState.seconds = Math.round((Date.now() - t0) / 1000);
        sendStatus();
        await sleep(500);
      }
      logLine(`engine not ready (attempt ${attempt} of ${MAX_ATTEMPTS}); ${attempt < MAX_ATTEMPTS ? 'retrying' : 'giving up'}`);
      killEngine();
      if (attempt < MAX_ATTEMPTS) await sleep(RETRY_PAUSE_MS[attempt - 1]); // give a busy PC time before the next try
    }
    engineState = { state: 'failed', attempt: MAX_ATTEMPTS, max: MAX_ATTEMPTS, firstStart: first, seconds: 0 };
    sendStatus();
    return false;
  } finally {
    supervising = false;
  }
}
ipcMain.handle('engine-status', async () => engineState);
ipcMain.handle('engine-retry', async () => superviseEngine());

let quitting = false;
function stopEngine() {
  quitting = true; // the start-up loop must not start a new engine while ARIA closes
  if (!engine) return;
  if (engineState.state !== 'ready') { killEngine(); return; } // not answering yet: stop it at once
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
    createWindow();
    superviseEngine();
  });
}
app.on('window-all-closed', () => { stopEngine(); app.quit(); });
app.on('before-quit', stopEngine);
