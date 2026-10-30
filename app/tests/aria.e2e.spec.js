// End-to-end tests: launch the real Electron app with the real Python engine.
// The chat uses a deterministic test brain (ARIA_TEST_BRAIN=scripted), except the "live" test (Ollama).
const { test, expect, _electron: electron } = require('@playwright/test');
const path = require('path');
const fs = require('fs');
const os = require('os');
const { execFileSync } = require('child_process');
const http = require('http');

const APP_DIR = path.resolve(__dirname, '..');
const ROOT = path.resolve(APP_DIR, '..');
const SHOTS = path.join(ROOT, 'docs', 'screenshots', 'e2e');
const PY = path.join(ROOT, '.venv', 'Scripts', 'python.exe');
process.env.OPENBLAS_NUM_THREADS = '1';
process.env.OMP_NUM_THREADS = '1';
fs.mkdirSync(SHOTS, { recursive: true });

function tempDirs() {
  const base = fs.mkdtempSync(path.join(os.tmpdir(), 'aria-e2e-'));
  for (const d of ['data', 'reports', 'knowledge']) fs.mkdirSync(path.join(base, d));
  return base;
}

async function launch(base, { live = false, exe = null, extraEnv = {} } = {}) {
  const env = {
    ...process.env,
    ARIA_DATA_DIR: path.join(base, 'data'),
    ARIA_REPORTS_DIR: path.join(base, 'reports'),
    ARIA_KNOWLEDGE_DIR: path.join(base, 'knowledge'),
    ARIA_KB_DB: path.join(ROOT, 'data', 'knowledge.db'), // the real indexed library (read for search)
    ARIA_ENV_FILE: path.join(base, '.env'),
  };
  if (!live) env.ARIA_TEST_BRAIN = 'scripted';
  else delete env.ARIA_TEST_BRAIN;
  delete env.ANTHROPIC_API_KEY;
  Object.assign(env, extraEnv);
  const app = exe ? await electron.launch({ executablePath: exe, env }) : await electron.launch({ args: [APP_DIR], env, cwd: APP_DIR });
  const page = await app.firstWindow();
  await page.setViewportSize({ width: 1360, height: 860 }).catch(() => {});
  return { app, page };
}

async function ready(page) {
  await expect(page.getByTestId('disclaimer-modal')).toBeVisible();
  await expect(page.getByTestId('disclaimer-ok')).toBeEnabled({ timeout: 90000 });
}
async function enter(page) {
  await ready(page);
  await page.getByTestId('disclaimer-ok').click();
  await expect(page.getByTestId('disclaimer-modal')).toBeHidden();
}
async function chat(page, text) {
  const before = await page.getByTestId('aria-reply').count();
  await page.getByTestId('chat-input').fill(text);
  await page.getByTestId('chat-send').click();
  await expect(page.getByTestId('aria-reply')).toHaveCount(before + 1, { timeout: 200000 });
  return page.getByTestId('aria-reply').last();
}
async function shot(page, name) { await page.screenshot({ path: path.join(SHOTS, name) }); }

let base, app, page;

test.describe.serial('ARIA desktop app', () => {
  test.beforeAll(async () => {
    base = tempDirs();
    ({ app, page } = await launch(base));
  });
  test.afterAll(async () => { if (app) await app.close(); });

  test('launch: disclaimer on startup, engine starts', async () => {
    await ready(page);
    await expect(page.getByTestId('disclaimer-text')).toHaveText('ARIA is an engineering assistant. All results must be checked and approved by a licensed engineer.');
    await shot(page, '01-startup-disclaimer.png');
    await page.getByTestId('disclaimer-ok').click();
    await expect(page.getByTestId('footer-disclaimer')).toContainText('must be checked and approved by a licensed engineer');
    await expect(page.getByTestId('brain-badge')).toContainText('Test brain');
  });

  test('chat: BT-01 concrete slab, numbers from the engine', async () => {
    const r = await chat(page, 'Compute concrete for a 6 x 4 m slab, 150 mm thick, add 5% waste.');
    const card = r.getByTestId('result-card').first();
    await expect(card).toBeVisible();
    await expect(card.getByTestId('formula')).toContainText('V = L × W × t');
    await expect(card).toContainText('3.780');
    await expect(card).toContainText('Volume with waste');
    await shot(page, '02-chat-calculation.png');
  });

  test('chat: BT-04 convert the previous result', async () => {
    const r = await chat(page, 'Convert that slab volume to cubic yards.');
    await expect(r.getByTestId('result-card')).toContainText('4.944');
  });

  test('chat: export Excel from the chat', async () => {
    await page.getByTestId('chat-export').click();
    const fc = page.getByTestId('file-card').last();
    await expect(fc).toBeVisible();
    const p = (await fc.getByTestId('file-path').textContent()).trim();
    expect(fs.existsSync(p)).toBeTruthy();
    const sheets = execFileSync(PY, ['-c', `from openpyxl import load_workbook;print('|'.join(load_workbook(r"${p}").sheetnames))`]).toString().trim();
    expect(sheets).toBe('Summary|Inputs|Calculations|Estimate|Notes & Disclaimer');
  });

  test('country: no country -> ARIA asks (BT-02)', async () => {
    await expect(page.getByTestId('active-country')).toHaveText('not set');
    const r = await chat(page, 'What is the minimum road right-of-way for a subdivision?');
    await expect(r).toContainText('Which country');
  });

  test('country: switch to PH -> cites the PH library (BT-03)', async () => {
    await page.getByTestId('country-select').selectOption('PH');
    await expect(page.getByTestId('active-country')).toHaveText('PH');
    const r = await chat(page, 'What does the code say about minimum road right-of-way?');
    const cite = r.getByTestId('citation-card');
    await expect(cite).toBeVisible();
    await expect(cite.getByTestId('citation').first()).toContainText(/BP 220|PD 957|PD 1096/);
    await shot(page, '03-chat-code-citation.png');
  });

  test('country: switch to AU -> Not in my library', async () => {
    await page.getByTestId('country-select').selectOption('AU');
    const r = await chat(page, 'What does the code say about minimum road right-of-way?');
    await expect(r).toContainText('Not in my library for AU.');
  });

  test('country: IT -> cites NTC 2018 section (BT-06)', async () => {
    await page.getByTestId('country-select').selectOption('IT');
    const r = await chat(page, 'Cite the NTC 2018 section on concrete cover.');
    await expect(r.getByTestId('citation').first()).toContainText('4.1.6.1.3');
  });

  test('units: switch to imperial -> results in ft³ / yd³', async () => {
    await page.getByTestId('country-select').selectOption('US');
    await page.getByTestId('units-imperial').click();
    const r = await chat(page, 'Compute concrete for a 20 x 15 ft slab, 6 in thick, add 10% waste.');
    const card = r.getByTestId('result-card').first();
    await expect(card).toContainText('yd³');
    await expect(card).toContainText('6.111');
    await shot(page, '04-chat-imperial.png');
    await page.getByTestId('units-metric').click();
  });

  test('forms: all 9 calculation tools work from the calculator forms', async () => {
    await page.getByTestId('country-select').selectOption('PH');
    await page.getByTestId('nav-calc').click();
    const expectations = {
      concrete_volume: '3.780', earthworks_average_end_area: '615.000', earthworks_prismoidal: '546.667',
      trench: '53.363', pavement: '120.000', curb_and_gutter: '200.000', rebar_weight: '551.111',
      formwork_area: '27.000', unit_convert: '156.954',
    };
    for (const [tool, value] of Object.entries(expectations)) {
      await page.getByTestId(`tab-${tool}`).click();
      await page.getByTestId('calc-run').click();
      const card = page.getByTestId('calc-output').getByTestId('result-card');
      await expect(card).toBeVisible();
      await expect(card).toContainText(value);
      if (tool === 'concrete_volume') await shot(page, '05-calculator-form.png');
    }
    // cost estimate form (GT-13 values)
    await page.getByTestId('tab-cost_estimate').click();
    const rows = page.getByTestId('items');
    const fillRow = async (i, vals) => { const inputs = rows.locator('tr').nth(i).locator('input'); for (let k = 0; k < 4; k++) await inputs.nth(k).fill(String(vals[k])); };
    await fillRow(1, ['Concrete (slab)', 3.78, 'm3', 6500]);
    await page.getByRole('button', { name: 'Add item', exact: true }).click();
    await fillRow(2, ['Reinforcing steel', 551.111, 'kg', 65]);
    await page.getByRole('button', { name: 'Add item', exact: true }).click();
    await fillRow(3, ['Formwork', 27, 'm2', 450]);
    await page.getByTestId('f-tax_pct').fill('12');
    await page.getByTestId('calc-run').click();
    const est = page.getByTestId('calc-output').getByTestId('result-card');
    await expect(est).toContainText('89,372.01');
    await shot(page, '06-calculator-estimate.png');
    // DXF
    await page.getByTestId('tab-read_dxf').click();
    await page.getByTestId('dxf-sample').click();
    const dxf = page.getByTestId('calc-output').getByTestId('result-card');
    await expect(dxf).toContainText('LOTS total area');
    await expect(dxf).toContainText('900.000');
    await shot(page, '07-dxf-reader.png');
  });

  test('forms: bad input is rejected with a clear message', async () => {
    await page.getByTestId('tab-concrete_volume').click();
    await page.getByTestId('f-length').fill('-6');
    await page.getByTestId('calc-run').click();
    await expect(page.getByTestId('calc-output').getByTestId('error-card')).toContainText('dimension must be greater than zero');
  });

  test('projects: create, add results, estimate, export Excel', async () => {
    await page.getByTestId('nav-projects').click();
    await page.getByTestId('np-name').fill('Greenfield Heights Phase 1');
    await page.getByTestId('np-country').selectOption('PH');
    await page.getByTestId('np-create').click();
    await expect(page.getByTestId('current-project')).toContainText('Greenfield Heights Phase 1');
    await page.getByTestId('nav-calc').click();
    for (const tool of ['concrete_volume', 'rebar_weight', 'formwork_area']) {
      await page.getByTestId(`tab-${tool}`).click();
      await page.getByTestId('calc-run').click();
      await page.getByTestId('calc-output').getByTestId('add-to-project').click();
      await expect(page.getByTestId('toast')).toContainText('Added to project');
    }
    await page.getByTestId('nav-projects').click();
    await expect(page.getByTestId('project-results').locator('.pitem')).toHaveCount(3);
    await page.getByTestId('pe-cont').fill('10');
    await page.getByTestId('pe-tax').fill('12');
    await page.getByTestId('pe-run').click();
    await expect(page.getByTestId('project-estimate')).toContainText('89,372.01');
    await shot(page, '08-project-estimate.png');
    await page.getByTestId('pe-export').click();
    const fc = page.getByTestId('project-estimate').getByTestId('file-card');
    await expect(fc).toBeVisible();
    const p = (await fc.getByTestId('file-path').textContent()).trim();
    expect(fs.existsSync(p)).toBeTruthy();
    const out = execFileSync(PY, ['-c', `from openpyxl import load_workbook
wb=load_workbook(r"${p}")
ws=wb["Estimate"]
print("|".join(wb.sheetnames)); print(ws["F7"].value); print([c.value for c in ws["H"] if isinstance(c.value,(int,float))][-1])
print(wb["Notes & Disclaimer"]["B1"].value)`]).toString();
    expect(out).toContain('Summary|Inputs|Calculations|Estimate|Notes & Disclaimer');
    expect(out).toContain('=ROUND(C7*E7,2)');
    expect(out).toContain('89372.01');
    expect(out).toContain('licensed engineer');
  });

  test('prices, library, settings pages and dark mode', async () => {
    await page.getByTestId('nav-prices').click();
    await page.getByTestId('price-country').selectOption('PH');
    const row = page.getByTestId('price-row').first();
    await row.getByTestId('price-input').fill('6600');
    await row.getByTestId('price-save').click();
    await expect(page.getByTestId('toast')).toContainText('Price saved');
    await shot(page, '09-unit-prices.png');
    await page.getByTestId('nav-library').click();
    await expect(page.getByTestId('lib-country-PH')).toContainText('document(s)');
    await shot(page, '10-library.png');
    await page.getByTestId('nav-settings').click();
    await expect(page.getByTestId('brain-status')).toContainText('Active brain');
    await shot(page, '11-settings.png');
    await page.getByTestId('theme-toggle').click();
    await page.getByTestId('nav-chat').click();
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
    await shot(page, '12-dark-mode.png');
    await page.getByTestId('theme-toggle').click();
  });

  test('projects: reopen after restart', async () => {
    await app.close();
    ({ app, page } = await launch(base));
    await enter(page);
    await page.getByTestId('nav-projects').click();
    await expect(page.getByTestId('project-item')).toHaveCount(1);
    await page.getByTestId('project-open').click();
    await expect(page.getByTestId('project-results').locator('.pitem')).toHaveCount(3);
    await expect(page.getByTestId('project-estimate')).toContainText('89,372.01');
  });
});

// Live smoke test with the real local brain (Ollama). Skipped if Ollama is not running.
function ollamaUp() {
  return new Promise((resolve) => {
    const req = http.get('http://localhost:11434/api/tags', (res) => { res.resume(); resolve(res.statusCode === 200); });
    req.on('error', () => resolve(false));
    req.setTimeout(3000, () => { req.destroy(); resolve(false); });
  });
}
test('live: chat with the Ollama brain (BT-01)', async () => {
  test.skip(!(await ollamaUp()), 'Ollama is not running');
  const b = tempDirs();
  const { app: a, page: p } = await launch(b, { live: true });
  try {
    await enter(p);
    await expect(p.getByTestId('brain-badge')).toContainText('Ollama', { timeout: 30000 });
    const r = await chat(p, 'Compute concrete for a 6 x 4 m slab, 150 mm thick, add 5% waste.');
    await expect(r.getByTestId('result-card').first()).toContainText('3.780');
    await p.screenshot({ path: path.join(SHOTS, '13-live-ollama-chat.png') });
  } finally { await a.close(); }
});

test('engine start: a failed start is retried by itself (first start after install)', async () => {
  const b = tempDirs();
  const { app: a, page: p } = await launch(b, { extraEnv: { ARIA_TEST_ENGINE_FAIL: '1' } });
  try {
    await ready(p);
    await expect(p.getByTestId('engine-status')).toContainText('Engine ready');
    await p.getByTestId('disclaimer-ok').click();
    await p.getByTestId('nav-calc').click();
    await p.getByTestId('tab-concrete_volume').click();
    await p.getByTestId('calc-run').click();
    await expect(p.getByTestId('calc-output').getByTestId('result-card')).toContainText('3.780');
  } finally { await a.close(); }
});

test('engine start: after 3 failed tries the start screen offers "Try again", and it works', async () => {
  const b = tempDirs();
  const { app: a, page: p } = await launch(b, { extraEnv: { ARIA_TEST_ENGINE_FAIL: '3' } });
  try {
    await expect(p.getByTestId('engine-retry')).toBeVisible({ timeout: 90000 });
    await expect(p.getByTestId('engine-status')).toContainText('did not start after 3 tries');
    await expect(p.getByTestId('disclaimer-ok')).toBeDisabled();
    await shot(p, '15-engine-start-failed.png');
    await p.getByTestId('engine-retry').click();
    await expect(p.getByTestId('disclaimer-ok')).toBeEnabled({ timeout: 90000 });
    await expect(p.getByTestId('engine-retry')).toBeHidden();
  } finally { await a.close(); }
});
