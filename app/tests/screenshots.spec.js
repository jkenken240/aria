// Portfolio screenshots taken with the REAL local brain (Ollama). Run with: ARIA_SCREENSHOTS=1 npx playwright test tests/screenshots.spec.js
const { test, expect, _electron: electron } = require('@playwright/test');
const path = require('path');
const fs = require('fs');
const os = require('os');

const APP_DIR = path.resolve(__dirname, '..');
const ROOT = path.resolve(APP_DIR, '..');
const SHOTS = path.join(ROOT, 'docs', 'screenshots');

test('portfolio screenshots with the Ollama brain', async () => {
  test.skip(process.env.ARIA_SCREENSHOTS !== '1', 'set ARIA_SCREENSHOTS=1');
  test.setTimeout(900000);
  const base = fs.mkdtempSync(path.join(os.tmpdir(), 'aria-shots-'));
  const env = { ...process.env, ARIA_DATA_DIR: path.join(base, 'data'), ARIA_REPORTS_DIR: path.join(base, 'reports'),
    ARIA_KNOWLEDGE_DIR: path.join(base, 'knowledge'), ARIA_KB_DB: path.join(ROOT, 'data', 'knowledge.db'),
    ARIA_ENV_FILE: path.join(base, '.env'), OPENBLAS_NUM_THREADS: '1' };
  delete env.ARIA_TEST_BRAIN;
  delete env.ANTHROPIC_API_KEY;
  const app = await electron.launch({ args: [APP_DIR], env, cwd: APP_DIR });
  const page = await app.firstWindow();
  await page.setViewportSize({ width: 1360, height: 860 }).catch(() => {});
  const shot = async (n) => {
    for (let i = 0; i < 5; i++) {
      try { await page.screenshot({ path: path.join(SHOTS, n) }); return; } catch (e) { await page.waitForTimeout(3000); }
    }
    throw new Error('screenshot failed: ' + n);
  };
  const chat = async (text) => {
    const n = await page.getByTestId('aria-reply').count();
    await page.getByTestId('chat-input').fill(text);
    await page.getByTestId('chat-send').click();
    await expect(page.getByTestId('aria-reply')).toHaveCount(n + 1, { timeout: 300000 });
    await page.waitForTimeout(300);
    return page.getByTestId('aria-reply').last();
  };
  try {
    await expect(page.getByTestId('disclaimer-ok')).toBeEnabled({ timeout: 120000 });
    await shot('01-startup-disclaimer.png');
    await page.getByTestId('disclaimer-ok').click();
    await expect(page.getByTestId('brain-badge')).toContainText('Ollama', { timeout: 30000 });
    await page.getByTestId('country-select').selectOption('PH');
    const r1 = await chat('Compute concrete for a 6 x 4 m slab, 150 mm thick, add 5% waste.');
    await r1.getByTestId('result-card').first().scrollIntoViewIfNeeded().catch(() => {});
    await shot('02-chat-calculation.png');
    const r2 = await chat('What does the code say about minimum road right-of-way?');
    await r2.scrollIntoViewIfNeeded();
    await shot('03-chat-code-citation.png');
    await page.getByTestId('country-select').selectOption('US');
    await page.getByTestId('units-imperial').click();
    await chat('Compute concrete for a 20 x 15 ft slab, 6 in thick, add 10% waste.');
    await shot('04-chat-imperial.png');
    await page.getByTestId('units-metric').click();
    await page.getByTestId('country-select').selectOption('PH');

    await page.getByTestId('nav-calc').click();
    await page.getByTestId('tab-concrete_volume').click();
    await page.getByTestId('calc-run').click();
    await shot('05-calculator-form.png');
    await page.getByTestId('tab-read_dxf').click();
    await page.getByTestId('dxf-sample').click();
    await expect(page.getByTestId('calc-output').getByTestId('result-card')).toBeVisible();
    await shot('07-dxf-reader.png');

    await page.getByTestId('nav-projects').click();
    await page.getByTestId('np-name').fill('Greenfield Heights Phase 1');
    await page.getByTestId('np-create').click();
    await page.getByTestId('nav-calc').click();
    for (const tool of ['concrete_volume', 'rebar_weight', 'formwork_area']) {
      await page.getByTestId(`tab-${tool}`).click();
      await page.getByTestId('calc-run').click();
      await page.getByTestId('calc-output').getByTestId('add-to-project').click();
    }
    await page.getByTestId('nav-projects').click();
    await page.getByTestId('pe-tax').fill('12');
    await page.getByTestId('pe-run').click();
    await expect(page.getByTestId('project-estimate')).toContainText('89,372.01');
    await shot('08-project-estimate.png');
    await page.getByTestId('project-estimate').getByTestId('result-card').scrollIntoViewIfNeeded();
    await shot('06-estimate-card.png');

    await page.getByTestId('nav-prices').click();
    await shot('09-unit-prices.png');
    await page.getByTestId('nav-library').click();
    await page.waitForTimeout(500);
    await shot('10-library.png');
    await page.getByTestId('nav-settings').click();
    await page.waitForTimeout(500);
    await shot('11-settings.png');
    await page.getByTestId('theme-toggle').click();
    await page.getByTestId('nav-chat').click();
    await shot('12-dark-mode.png');
    await page.getByTestId('theme-toggle').click();
  } finally {
    await app.close();
  }
});
