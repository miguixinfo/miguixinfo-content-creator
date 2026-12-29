import { defineConfig } from 'vitest/config';

export default defineConfig({
  test: {
    globalSetup: ['tests/support/tmpdir.ts'],
    projects: [
      { extends: true, test: { name: 'unit', include: ['tests/unit/**/*.test.{ts,tsx}'] } },
      // Launches the real `mcc`, so it needs uv and Python: `make dashboard` runs it.
      {
        extends: true,
        test: { name: 'contract', include: ['tests/contract/**/*.test.ts'], testTimeout: 60_000 },
      },
      // The built panel, as `npm start` runs it: needs `npm run build` and the real `mcc`.
      {
        extends: true,
        test: { name: 'smoke', include: ['tests/smoke/**/*.test.ts'], testTimeout: 60_000 },
      },
    ],
    coverage: {
      provider: 'v8',
      include: ['src/**/*.{ts,tsx}'],
      // Type declarations only, and the two lines that mount the page.
      exclude: ['src/shared/generated/**', 'src/web/main.tsx'],
      thresholds: { lines: 85, statements: 85, functions: 85, branches: 80 },
    },
  },
});
