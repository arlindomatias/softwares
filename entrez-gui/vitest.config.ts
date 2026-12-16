import { defineConfig } from 'vitest/config';

export default defineConfig({
  test: {
    environment: 'node',
    include: ['tests/unit/core/**/*.test.ts', 'tests/unit/renderer/**/*.test.{ts,tsx}'],
    exclude: ['node_modules/**', 'dist/**', 'out/**'],
  },
});
