import { spawnSync } from 'node:child_process';
import { expect, test } from '@playwright/test';

/** The check of the live site (scripts/check-live.mjs), run on the build that these tests serve. */
const check = (url: string) => spawnSync(process.execPath, ['scripts/check-live.mjs', '--url', url], { encoding: 'utf8', env: { ...process.env, GITHUB_ACTIONS: '', GITHUB_STEP_SUMMARY: '' } });

test('the live check passes on the site as vercel.json describes it', ({ baseURL }) => {
  const result = check(baseURL ?? '');
  expect(result.stderr).toBe('');
  expect(result.stdout).toMatch(/^Live site OK: \d+ addresses on http:\/\/127\.0\.0\.1:\d+, built from [0-9a-f]{40}\.\n$/);
  expect(result.status).toBe(0);
});

test('the live check fails on a site served without the policy, and names the header', ({ baseURL }) => {
  // The server that answers as a preview deployment, which playwright.config.ts starts for WebKit.
  const preview = new URL(baseURL ?? '');
  preview.port = String(Number(preview.port) + 2);
  const result = check(preview.origin);
  expect(result.status).toBe(1);
  expect(result.stderr).toContain('- /: Content-Security-Policy is missing, not "default-src');
  expect(result.stderr).not.toContain('X-Frame-Options');
});

test('the live check fails when nothing answers', () => {
  test.setTimeout(90_000);
  const result = check('http://127.0.0.1:9');
  expect(result.status).toBe(1);
  expect(result.stderr).toContain('- /sitemap-0.xml: ');
});
