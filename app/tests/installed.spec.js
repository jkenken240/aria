// Installer test: launch the INSTALLED ARIA.exe and run one calculation.
// Runs only when ARIA_INSTALLED_EXE points to the installed app.
const { test, expect, _electron: electron } = require('@playwright/test');
const path = require('path');
const fs = require('fs');
const os = require('os');

const EXE = process.env.ARIA_INSTALLED_EXE;
test('installed app: launches, disclaimer, one calculation', async () => {
  test.skip(!EXE, 'set ARIA_INSTALLED_EXE to run');
  const base = fs.mkdtempSync(path.join(os.tmpdir(), 'aria-inst-'));
  const env = { ...process.env, ARIA_DATA_DIR: path.join(base, 'data'), ARIA_REPORTS_DIR: path.join(base, 'reports'),
    ARIA_KNOWLEDGE_DIR: path.join(base, 'knowledge'), ARIA_ENV_FILE: path.join(base, '.env'), OPENBLAS_NUM_THREADS: '1' };
  delete env.ARIA_TEST_BRAIN;
  const app = await electron.launch({ executablePath: EXE, env });
  try {
    const page = await app.firstWindow();
    await expect(page.getByTestId('disclaimer-text')).toContainText('licensed engineer');
    await expect(page.getByTestId('disclaimer-ok')).toBeEnabled({ timeout: 120000 });
    await page.getByTestId('disclaimer-ok').click();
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
