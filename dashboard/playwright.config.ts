import { defineConfig } from '@playwright/test';

// The browser: the one of Playwright, or the one that `MCC_E2E_CHROME` names (the CI uses the
// Chrome of its image).
const chrome = process.env.MCC_E2E_CHROME;

export default defineConfig({
  testDir: 'tests/e2e',
  testMatch: '**/*.spec.ts',
  // One store for all, and each test starts its own panel.
  workers: 1,
  forbidOnly: true,
  retries: 0,
  timeout: 60_000,
  reporter: 'list',
  use: {
    locale: 'es-ES',
    ...(chrome ? { launchOptions: { executablePath: chrome } } : {}),
  },
});
