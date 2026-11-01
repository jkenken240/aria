// Installer test: launch the INSTALLED ARIA.exe and run one calculation.
// Runs only when ARIA_INSTALLED_EXE points to the installed app.
const { test, expect, _electron: electron } = require('@playwright/test');
const path = require('path');
const fs = require('fs');
const os = require('os');

const EXE = process.env.ARIA_INSTALLED_EXE;
test('installed app: launches, disclaimer, one calculation', async () => {
  test.skip(!EXE, 'set ARIA_INSTALLED_EXE to run');
  test.setTimeout(12 * 60 * 1000); // a first start may need 3 tries of up to 3 minutes each
  const base = fs.mkdtempSync(path.join(os.tmpdir(), 'aria-inst-'));
  const env = { ...process.env, ARIA_DATA_DIR: path.join(base, 'data'), ARIA_REPORTS_DIR: path.join(base, 'reports'),
    ARIA_KNOWLEDGE_DIR: path.join(base, 'knowledge'), ARIA_ENV_FILE: path.join(base, '.env'), OPENBLAS_NUM_THREADS: '1',
    ARIA_USER_DATA_DIR: path.join(base, 'userdata'),
    ARIA_KB_DB: path.join(base, 'data', 'kb.db'), ARIA_LIBRARY_SOURCE: process.env.ARIA_LIBRARY_SOURCE || 'E:\ARIA\knowledge' };
  delete env.ARIA_TEST_BRAIN;
  const app = await electron.launch({ executablePath: EXE, env });
  try {
    const page = await app.firstWindow();
    await expect(page.getByTestId('disclaimer-text')).toContainText('licensed engineer');
    const t0 = Date.now();
    await expect(page.getByTestId('disclaimer-ok')).toBeEnabled({ timeout: 11 * 60 * 1000 });
    console.log(`ENGINE-READY-SECONDS ${Math.round((Date.now() - t0) / 1000)}`);
    const elog = path.join(base, 'userdata', 'engine.log');
    if (fs.existsSync(elog)) {
      const lines = fs.readFileSync(elog, 'utf8').split(/\r?\n/).filter((l) => /ready|not ready|exited|could not/.test(l));
      console.log('ENGINE-LOG ' + lines.join(' | '));
    }
    await page.getByTestId('disclaimer-ok').click();
    // first run: the installed app has an empty library -> "Import library" step must load the documents (PH > 0)
    await expect(page.getByTestId('import-modal')).toBeVisible({ timeout: 60000 });
    await page.getByTestId('import-go').click();
    await expect(page.getByTestId('import-progress')).toContainText('Done:', { timeout: 20 * 60 * 1000 });
    const ph = /PH (\d+)/.exec(await page.getByTestId('import-progress').innerText());
    console.log('PH-DOCS ' + (ph && ph[1]));
    expect(Number(ph && ph[1])).toBeGreaterThan(0);
    await expect(page.getByTestId('import-modal')).toBeHidden({ timeout: 30000 });
    await page.getByTestId('nav-calc').click();
    await page.getByTestId('tab-concrete_volume').click();
    await page.getByTestId('calc-run').click();
    const card = page.getByTestId('calc-output').getByTestId('result-card');
    await expect(card).toContainText('3.780');
    await page.screenshot({ path: path.join(__dirname, '..', '..', 'docs', 'screenshots', 'e2e', '14-installed-app.png') });
    const info = await app.evaluate(({ app: a }) => ({ packaged: a.isPackaged, version: a.getVersion() }));
    expect(info.packaged).toBe(true);
  } finally {
    await app.close();
  }
});
