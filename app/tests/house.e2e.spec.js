// End-to-end tests for Stage 1 Final: house estimate page, editable assumptions, Excel BOQ, chat house flow,
// experience badge, library counts and the first-run "Import library" step. Temp folders are on E: (CLAUDE.md).
const { test, expect, _electron: electron } = require('@playwright/test');
const path = require('path');
const fs = require('fs');
const { execFileSync } = require('child_process');

const APP_DIR = path.resolve(__dirname, '..');
const ROOT = path.resolve(APP_DIR, '..');
const SHOTS = path.join(ROOT, 'docs', 'screenshots', 'e2e');
const PY = path.join(ROOT, '.venv', 'Scripts', 'python.exe');
const TMP = path.join(ROOT, '.tmp');
fs.mkdirSync(SHOTS, { recursive: true });
fs.mkdirSync(TMP, { recursive: true });

function tempDirs() {
  const base = fs.mkdtempSync(path.join(TMP, 'aria-house-e2e-'));
  for (const d of ['data', 'reports', 'knowledge']) fs.mkdirSync(path.join(base, d));
  return base;
}

async function launch(base, extraEnv = {}) {
  const env = {
    ...process.env,
    ARIA_DATA_DIR: path.join(base, 'data'),
    ARIA_REPORTS_DIR: path.join(base, 'reports'),
    ARIA_KNOWLEDGE_DIR: path.join(base, 'knowledge'),
    ARIA_KB_DB: path.join(ROOT, 'data', 'knowledge.db'),
    ARIA_ENV_FILE: path.join(base, '.env'),
    ARIA_TEST_BRAIN: 'scripted',
    OPENBLAS_NUM_THREADS: '1',
    OMP_NUM_THREADS: '1',
    ...extraEnv,
  };
  delete env.ANTHROPIC_API_KEY;
  const app = await electron.launch({ args: [APP_DIR], env, cwd: APP_DIR });
  const page = await app.firstWindow();
  await page.setViewportSize({ width: 1360, height: 860 }).catch(() => {});
  return { app, page };
}
async function enter(page) {
  await expect(page.getByTestId('disclaimer-ok')).toBeEnabled({ timeout: 120000 });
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
async function shot(page, name) { await page.screenshot({ path: path.join(SHOTS, name), fullPage: false }); }
function money(t) { return Number(String(t).replace(/[^0-9.]/g, '')); }

let base, app, page;

test.describe.serial('House estimate (Stage 1 Final)', () => {
  test.beforeAll(async () => { base = tempDirs(); ({ app, page } = await launch(base)); });
  test.afterAll(async () => { if (app) await app.close(); });

  test('form -> assumptions shown before pricing -> edit one -> confirm -> estimate', async () => {
    await enter(page);
    await page.getByTestId('country-select').selectOption('PH');
    await expect(page.getByTestId('experience-badge')).toContainText('Experience level: 2 of 6 (PH)');
    await page.getByTestId('nav-house').click();
    const f = page.getByTestId('house-form');
    await expect(f.getByTestId('h-length')).toBeVisible();
    await f.getByTestId('h-length').fill('7');
    await f.getByTestId('h-width').fill('7');
    await f.getByTestId('h-height').fill('3');
    await f.getByTestId('h-bedrooms').fill('2');
    await f.getByTestId('h-toilets').fill('1');
    await f.getByTestId('h-finish').selectOption('premium');
    await f.getByTestId('h-furnished').selectOption('full');
    await expect(page.getByTestId('finish-help')).toContainText('porcelain');
    await f.getByTestId('house-assume').click();
    const card = page.getByTestId('house-assumptions');
    await expect(card).toBeVisible();
    await expect(card).toContainText('TYPICAL — confirm with your engineer');
    await expect(card.getByTestId('experience-line')).toContainText('Experience level: 2 of 6');
    await expect(page.getByTestId('house-estimate')).toHaveCount(0); // no pricing yet
    await shot(page, '16-house-assumptions.png');
    // unchanged assumptions give the golden total (GH-01)
    await card.getByTestId('house-confirm').click();
    const est = page.getByTestId('house-estimate');
    await expect(est).toBeVisible();
    await expect(est.getByTestId('construction-total')).toHaveText('PHP 2,930,597.11');
    await shot(page, '17-house-estimate.png');
    // edit one assumption: footing length 1.2 -> 1.5 m, then confirm again
    await f.getByTestId('house-assume').click();
    const c2 = page.getByTestId('house-assumptions');
    await c2.getByTestId('as-footing.l').fill('1.5');
    await c2.getByTestId('house-confirm').click();
    const est2 = page.getByTestId('house-estimate');
    await expect(est2).toBeVisible();
    const total2 = money(await est2.getByTestId('construction-total').innerText());
    expect(total2).toBeGreaterThan(2930597.11);
    await expect(est2.getByTestId('boq-table')).toContainText('RC frame');
    await expect(est2.getByTestId('code-table')).toContainText('PASS');
    await expect(est2.getByTestId('code-table')).toContainText('PD 1096');
    await expect(est2).toContainText('Permits and plans');
    await expect(est2).toContainText('Clean-up and turnover');
    // export Excel and open it: check key cells
    await est2.getByTestId('house-export').click();
    const fc = est2.getByTestId('file-card');
    await expect(fc).toBeVisible({ timeout: 60000 });
    const file = (await fc.getByTestId('file-path').innerText()).trim();
    expect(fs.existsSync(file)).toBeTruthy();
    const script = [
      'import json,sys', 'from openpyxl import load_workbook', 'wb=load_workbook(sys.argv[1])',
      'b=wb["BOQ"]', 'rows=[b.cell(row=r,column=2).value for r in range(4,60)]',
      'm=wb["Markups"]', 'a=wb["Assumptions"]',
      'fl=[a.cell(row=r,column=3).value for r in range(4,200) if a.cell(row=r,column=2).value=="Footing length"]',
      's=wb["Summary"]', 'txt=" ".join(str(s.cell(row=r,column=c).value or "") for r in range(1,30) for c in (1,2))',
      'print(json.dumps({"sheets":wb.sheetnames,"codes":rows,"total":m["D12"].value,"formula":m["C5"].value,"footing":fl,"summary":txt}))'];
    const out = JSON.parse(execFileSync(PY, ['-c', script.join('\n'), file]).toString());
    expect(out.sheets).toEqual(['Summary', 'Assumptions', 'Quantities', 'Materials', 'BOQ', 'Markups', 'Labor & Schedule', 'Ratio Checks', 'Code Checks', 'Notes & Disclaimer']);
    expect(out.codes).toContain('frame_concrete');
    expect(out.total).toBeCloseTo(total2, 2);
    expect(out.formula).toBe('=ROUND(C4*B5/100,2)');
    expect(out.footing).toEqual([1.5]);
    expect(out.summary).toContain('licensed engineer');
    expect(out.summary).toContain('Experience level: 2 of 6');
  });

  test('chat: whole-house request -> assumptions card -> confirm -> full scope answer', async () => {
    await page.getByTestId('nav-chat').click();
    const r1 = await chat(page, 'Estimate a 7x7 m bungalow, 3 m height, premium, fully furnished, PH, include workers and professional fees');
    await expect(r1.getByTestId('house-assumptions')).toBeVisible();
    await expect(r1).toContainText('What I assumed');
    await expect(r1).not.toContainText('What are the floor');
    const before = await page.getByTestId('aria-reply').count();
    await r1.getByTestId('house-confirm').click();
    await expect(page.getByTestId('aria-reply')).toHaveCount(before + 1, { timeout: 120000 });
    const r2 = page.getByTestId('aria-reply').last();
    await expect(r2.getByTestId('house-estimate')).toBeVisible();
    await expect(r2.getByTestId('construction-total')).toHaveText('PHP 2,930,597.11');
    for (const t of ['Permits and plans', 'MEPF rough-in', 'Furnishing', 'labor', 'PROJECT TOTAL', 'Workers and time', 'Code checks']) {
      await expect(r2).toContainText(t);
    }
    await expect(r2).not.toContainText('{"');
    await shot(page, '18-chat-house-estimate.png');
  });

  test('switch country and units: US house in feet, metric switch converts', async () => {
    await page.getByTestId('country-select').selectOption('US');
    await expect(page.getByTestId('experience-badge')).toContainText('(US)');
    await page.getByTestId('units-imperial').click();
    await page.getByTestId('nav-house').click();
    const f = page.getByTestId('house-form');
    await expect(f).toContainText('ft');
    await f.getByTestId('h-length').fill('30');
    await f.getByTestId('h-width').fill('40');
    await f.getByTestId('house-assume').click();
    const card = page.getByTestId('house-output').getByTestId('house-assumptions');
    await expect(card).toContainText('Wall');
    await card.getByTestId('house-confirm').click();
    const est = page.getByTestId('house-output').getByTestId('house-estimate');
    await expect(est.getByTestId('construction-total')).toContainText('USD');
    await expect(est).toContainText('ft2');
    await page.getByTestId('units-metric').click();
    await page.getByTestId('nav-house').click();
    await f.getByTestId('h-length').fill('10');
    await f.getByTestId('h-width').fill('12');
    await f.getByTestId('house-assume').click();
    await page.getByTestId('house-output').getByTestId('house-assumptions').getByTestId('house-confirm').click();
    await expect(page.getByTestId('house-output').getByTestId('house-estimate')).toContainText('converted');
  });

  test('settings: library document count per country, lessons list', async () => {
    await page.getByTestId('nav-settings').click();
    await expect(page.getByTestId('lib-count-PH')).toContainText(/PH: [1-9]/);
    await expect(page.getByTestId('lib-counts')).toContainText('AU: 0');
    await expect(page.getByTestId('lessons-list')).toBeVisible();
    await shot(page, '19-settings-library-lessons.png');
  });
});

test('first run: empty library -> "Import library" step imports the documents', async () => {
  const b = tempDirs();
  const src = path.join(b, 'source');
  fs.mkdirSync(path.join(src, 'ph'), { recursive: true });
  fs.writeFileSync(path.join(src, 'ph', 'test_rules.txt'), 'SECTION 1. Title\nA test document about septic tanks and rooms.\n');
  const { app: a2, page: p2 } = await launch(b, { ARIA_KB_DB: path.join(b, 'data', 'kb.db'), ARIA_LIBRARY_SOURCE: src });
  try {
    await enter(p2);
    await expect(p2.getByTestId('import-modal')).toBeVisible({ timeout: 30000 });
    await expect(p2.getByTestId('import-path')).toHaveValue(src);
    await shot(p2, '20-first-run-import.png');
    await p2.getByTestId('import-go').click();
    await expect(p2.getByTestId('import-progress')).toContainText('PH 1', { timeout: 120000 });
    await p2.getByTestId('nav-settings').click();
    await expect(p2.getByTestId('lib-count-PH')).toContainText('PH: 1');
  } finally { await a2.close(); }
});
