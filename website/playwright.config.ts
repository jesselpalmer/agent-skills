import { defineConfig, devices } from '@playwright/test';

// Not 4321, Astro's dev server port, so a running `npm run dev` is never mistaken for the built
// site, and not 4322, which Lighthouse uses. The build with the visit counters
// (npm run build:analytics) is served on the next port.
const port = Number(process.env['PORT'] ?? 4323);
const analyticsPort = port + 1;
const previewPort = port + 2;
// A Chromium binary to use instead of Playwright's own download, for machines that already
// have one. CI installs Playwright's browser and leaves this unset.
const executablePath = process.env['PLAYWRIGHT_CHROMIUM_EXECUTABLE'];
const chromium = { ...devices['Desktop Chrome'], ...(executablePath ? { launchOptions: { executablePath } } : {}) };
// What runs in the other engines (npm run test:engines): the controls, the parts list, the recorded
// runs, and the tests tagged @engines. The rest checks the build's output, or uses what only
// Chromium offers.
const engines = { grep: /(control|parts|runs)\.spec\.ts|@engines/, testIgnore: ['analytics.spec.ts', 'live.spec.ts', 'screenshots.spec.ts'] };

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
  },
  projects: [
    { name: 'chromium', use: chromium, testIgnore: 'analytics.spec.ts' },
    {
      name: 'analytics',
      use: { ...chromium, baseURL: `http://127.0.0.1:${analyticsPort}` },
      testMatch: 'analytics.spec.ts',
    },
    { name: 'firefox', use: { ...devices['Desktop Firefox'] }, ...engines },
    {
      name: 'webkit',
      // WebKit applies the policy's upgrade-insecure-requests to 127.0.0.1 too, where nothing answers
      // over https, so it gets the site as a preview deployment serves it: the same without the policy.
      use: { ...devices['Desktop Safari'], baseURL: `http://127.0.0.1:${previewPort}` },
      ...engines,
    },
  ],
  // The tests run against the built site (npm run build and npm run build:analytics first), served
  // with vercel.json's URLs and headers. Locally, a serve.mjs already running on a port is reused.
  webServer: [
    {
      command: `node scripts/serve.mjs --port ${port}`,
      url: `http://127.0.0.1:${port}/`,
      reuseExistingServer: !process.env['CI'],
    },
    {
      command: `node scripts/serve.mjs --port ${analyticsPort} --dist dist-analytics`,
      url: `http://127.0.0.1:${analyticsPort}/`,
      reuseExistingServer: !process.env['CI'],
    },
    {
      command: `node scripts/serve.mjs --port ${previewPort} --host codepail-preview.vercel.app`,
      url: `http://127.0.0.1:${previewPort}/`,
      reuseExistingServer: !process.env['CI'],
    },
  ],
});
