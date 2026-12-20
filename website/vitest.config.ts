import { defineConfig } from 'vitest/config';

export default defineConfig({
  test: {
    include: ['tests/unit/**/*.test.ts'],
    // The repository loader reads files relative to the website folder.
    root: '.',
  },
});
