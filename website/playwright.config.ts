import { defineConfig, devices } from '@playwright/test';

// Not 4321, Astro's dev server port, so a running `npm run dev` is never mistaken for the built
// site, and not 4322, which Lighthouse uses.
const port = Number(process.env['PORT'] ?? 4323);
// A Chromium binary to use instead of Playwright's own download, for machines that already
// have one. CI installs Playwright's browser and leaves this unset.
const executablePath = process.env['PLAYWRIGHT_CHROMIUM_EXECUTABLE'];

export default defineConfig({
  testDir: 'tests/e2e',
  outputDir: 'test-results',
  fullyParallel: true,
  forbidOnly: Boolean(process.env['CI']),
  retries: process.env['CI'] ? 1 : 0,
  reporter: process.env['CI'] ? [['github'], ['html', { open: 'never' }]] : 'list',
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    trace: 'off',
    ...(executablePath ? { launchOptions: { executablePath } } : {}),
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  // The tests run against the built site (npm run build first), served with vercel.json's URLs and
  // headers. Locally, a serve.mjs already running on this port is reused.
  webServer: {
    command: `node scripts/serve.mjs --port ${port}`,
    url: `http://127.0.0.1:${port}/`,
    reuseExistingServer: !process.env['CI'],
  },
});
