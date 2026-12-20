/**
 * Lighthouse CI: audits the built site, served with vercel.json's headers, and fails when a page's
 * median score over three runs is below 95 in any category. One run is too noisy on CI runners,
 * where a single slow run can cost a page more than 20 performance points.
 * Run with: npm run build && npm run lighthouse, then npm run lighthouse:summary for a table.
 * Set CHROME_PATH to use a particular Chrome or Chromium.
 */
const port = 4322;
const pages = ['/', '/skills', '/skills/ci', '/install', '/trust', '/about', '/demos/ci'];

module.exports = {
  ci: {
    collect: {
      startServerCommand: `node scripts/serve.mjs --port ${port}`,
      // serve.mjs prints "Serving dist as codepail.dev at ..." once it is listening.
      startServerReadyPattern: 'Serving',
      url: pages.map((page) => `http://127.0.0.1:${port}${page}`),
      numberOfRuns: 3,
      settings: {
        chromeFlags: '--no-sandbox --headless=new',
      },
    },
    assert: {
      aggregationMethod: 'median',
      assertions: {
        'categories:performance': ['error', { minScore: 0.95 }],
        'categories:accessibility': ['error', { minScore: 0.95 }],
        'categories:best-practices': ['error', { minScore: 0.95 }],
        'categories:seo': ['error', { minScore: 0.95 }],
      },
    },
    upload: {
      target: 'filesystem',
      outputDir: '.lighthouseci',
      reportFilenamePattern: '%%PATHNAME%%-%%DATETIME%%-report.%%EXTENSION%%',
    },
  },
};
