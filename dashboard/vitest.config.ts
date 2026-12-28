import { defineConfig } from 'vitest/config';

export default defineConfig({
  test: {
    projects: [
      { test: { name: 'unit', include: ['tests/unit/**/*.test.{ts,tsx}'] } },
      // Launches the real `mcc`, so it needs uv and Python: `make dashboard` runs it.
      { test: { name: 'contract', include: ['tests/contract/**/*.test.ts'], testTimeout: 60_000 } },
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
