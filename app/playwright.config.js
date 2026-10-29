// Playwright end-to-end tests for the ARIA Electron app.
const { defineConfig } = require('@playwright/test');
module.exports = defineConfig({
  testDir: './tests',
  timeout: 240000,
  expect: { timeout: 30000 },
  workers: 1,
  retries: 0,
  reporter: [['list'], ['json', { outputFile: '../docs/e2e-results.json' }]],
});
