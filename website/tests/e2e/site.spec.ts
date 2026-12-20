import { spawn } from 'node:child_process';
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import path from 'node:path';
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';
import { sitemapPages } from './pages.ts';

const pages = sitemapPages();
const skillFolders = readdirSync(path.resolve('..', 'skills')).filter((name) => existsSync(path.resolve('..', 'skills', name, 'SKILL.md')));
const vercel = JSON.parse(readFileSync('vercel.json', 'utf8')) as {
  headers: { source: string; has?: { type: string; value: string }[]; headers: { key: string; value: string }[] }[];
};
const headerValue = (key: string) =>
  vercel.headers.flatMap((rule) => rule.headers).find((header) => header.key === key)?.value;

/** Console errors and Content-Security-Policy violations while a page loads. */
function collectProblems(page: Page): string[] {
  const problems: string[] = [];
  page.on('console', (message) => {
    if (message.type() === 'error') problems.push(message.text());
  });
  page.on('pageerror', (error) => problems.push(error.message));
  page.on('requestfailed', (request) => problems.push(`${request.url()}: ${request.failure()?.errorText}`));
  return problems;
}

test('the sitemap lists the home page, the catalog and a page for every skill folder', () => {
  expect(pages).toContain('/');
  expect(pages).toContain('/skills');
  expect(pages.filter((page) => page.startsWith('/skills/')).sort()).toEqual(skillFolders.map((name) => `/skills/${name}`).sort());
});

for (const path of pages) {
  test(`${path} loads cleanly and passes axe`, async ({ page }) => {
    const problems = collectProblems(page);
    const response = await page.goto(path);
    expect(response?.status()).toBe(200);
    // Anything after it, such as a script a page put outside its layout, is invalid HTML.
    expect((await response?.text())?.trimEnd()).toMatch(/<\/html>$/);
    await expect(page.locator('h1')).toHaveCount(1);
    await expect(page).toHaveTitle(/Codepail/);
    const canonical = await page.locator('link[rel="canonical"]').getAttribute('href');
    expect(canonical).toBe(new URL(path, 'https://codepail.dev').href);
    const results = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice'])
      .analyze();
    expect(results.violations.map((v) => `${v.id}: ${v.help} (${v.nodes.length})`)).toEqual([]);
    expect(problems).toEqual([]);
  });
}

test("a build without the counters' IDs counts nothing and says nothing about counting", async ({ page }) => {
  const outside: string[] = [];
  page.on('request', (request) => {
    if (!request.url().startsWith('http://127.0.0.1')) outside.push(request.url());
  });
  await page.goto('/');
  await page.waitForLoadState('networkidle');
  await expect(page.locator('#analytics-settings')).toHaveCount(0);
  await expect(page.locator('.footer-note')).toHaveCount(0);
  expect(outside).toEqual([]);
});

test('unknown pages get the 404 page with a 404 status, kept out of search', async ({ page }) => {
  const response = await page.goto('/no-such-page');
  expect(response?.status()).toBe(404);
  await expect(page.locator('h1')).toBeVisible();
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute('content', /noindex/);
});

test('old-style URLs redirect to the clean ones', async ({ request }) => {
  const redirects: [string, string][] = [
    ['/skills/ci.html', '/skills/ci'],
    ['/skills/ci/', '/skills/ci'],
    ['/index.html', '/'],
  ];
  for (const [from, to] of redirects) {
    const response = await request.get(from, { maxRedirects: 0 });
    expect(response.status(), from).toBe(308);
    expect(new URL(response.headers()['location'] ?? '', 'http://localhost').pathname, from).toBe(to);
  }
});

test("responses carry vercel.json's security headers and production CSP", async ({ request }) => {
  const response = await request.get('/');
  const headers = response.headers();
  expect(headers['content-security-policy']).toBe(headerValue('Content-Security-Policy'));
  expect(headers['content-security-policy']).toContain("script-src 'self'");
  expect(headers['x-frame-options']).toBe('DENY');
  expect(headers['x-content-type-options']).toBe('nosniff');
  expect(headers['referrer-policy']).toBe('strict-origin-when-cross-origin');
});

test('built scripts and styles are cached for a year', async ({ page, request }) => {
  await page.goto('/');
  const asset = await page.locator('script[src^="/_astro/"], link[rel="stylesheet"][href^="/_astro/"]').first().evaluate(
    (element) => element.getAttribute('src') ?? element.getAttribute('href'),
  );
  expect(asset).toBeTruthy();
  const response = await request.get(asset ?? '');
  expect(response.headers()['cache-control']).toBe('public, max-age=31536000, immutable');
});

test.describe('other hosts', () => {
  /** Run serve.mjs as another host, as Vercel would see a request for it. */
  async function serveAs(host: string, port: number) {
    const server = spawn(process.execPath, ['scripts/serve.mjs', '--port', String(port), '--host', host]);
    await new Promise<void>((resolve, reject) => {
      server.stdout.on('data', (data: Buffer) => data.toString().includes('Serving') && resolve());
      server.on('exit', (code) => reject(new Error(`serve.mjs exited with ${code}`)));
    });
    return server;
  }

  test('www and codepail.com redirect to codepail.dev, keeping the path and query', async ({ request }) => {
    for (const [host, port] of [['www.codepail.dev', 4331], ['codepail.com', 4332]] as const) {
      const server = await serveAs(host, port);
      try {
        const response = await request.get(`http://127.0.0.1:${port}/skills/ci?from=test`, { maxRedirects: 0 });
        expect(response.status(), host).toBe(308);
        expect(response.headers()['location'], host).toBe('https://codepail.dev/skills/ci?from=test');
      } finally {
        server.kill();
      }
    }
  });

  test('preview deployments get no CSP, so the Vercel toolbar can load', async ({ request }) => {
    const server = await serveAs('codepail-git-branch.vercel.app', 4333);
    try {
      const response = await request.get('http://127.0.0.1:4333/');
      expect(response.status()).toBe(200);
      expect(response.headers()['content-security-policy']).toBeUndefined();
      expect(response.headers()['x-frame-options']).toBe('DENY');
    } finally {
      server.kill();
    }
  });
});

test('the skip link is the first stop and moves focus to the content', async ({ page }) => {
  await page.goto('/skills/ci');
  await page.keyboard.press('Tab');
  const skip = page.getByRole('link', { name: 'Skip to content' });
  await expect(skip).toBeFocused();
  await expect(skip).toBeVisible();
  await page.keyboard.press('Enter');
  await expect(page.locator('main')).toBeFocused();
});

test('the main navigation reaches every section and marks where you are', async ({ page }) => {
  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Main' });
  for (const [name, path] of [
    ['Skills', '/skills'],
    ['Get started', '/start'],
    ['Trust', '/trust'],
    ['About', '/about'],
  ] as const) {
    await nav.getByRole('link', { name, exact: true }).click();
    await expect(page).toHaveURL(path);
    await expect(nav.getByRole('link', { name, exact: true })).toHaveAttribute('aria-current', 'page');
  }
  // Runs live on the home page; a run's own page marks Runs as the section you are in.
  await nav.getByRole('link', { name: 'Runs', exact: true }).click();
  await expect(page).toHaveURL('/#runs');
  await expect(page.locator('#runs')).toBeInViewport();
  for (const [path, item] of [
    ['/skills/ci', 'Skills'],
    ['/runs/ci', 'Runs'],
  ] as const) {
    await page.goto(path);
    await expect(nav.getByRole('link', { name: item, exact: true })).toHaveAttribute('aria-current', 'true');
  }
});

test.describe('the menu on narrow screens', () => {
  test.use({ viewport: { width: 600, height: 800 } });

  test('opens from the Menu button, closes on Escape and on a link to this page', async ({ page }) => {
    await page.goto('/');
    const menu = page.locator('#site-menu');
    await expect(menu).toBeHidden();
    await page.getByRole('button', { name: 'Menu' }).click();
    await expect(menu.getByRole('link', { name: 'Get started' })).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(menu).toBeHidden();
    await page.getByRole('button', { name: 'Menu' }).click();
    await menu.getByRole('link', { name: 'Runs' }).click();
    await expect(page).toHaveURL('/#runs');
    await expect(menu).toBeHidden();
  });

  test('works without JavaScript', async ({ browser }) => {
    const context = await browser.newContext({ javaScriptEnabled: false, viewport: { width: 600, height: 800 } });
    const page = await context.newPage();
    await page.goto('/');
    await page.getByRole('button', { name: 'Menu' }).click();
    await page.locator('#site-menu').getByRole('link', { name: 'Trust' }).click();
    await expect(page).toHaveURL('/trust');
    await context.close();
  });

  test('holds GitHub too on the narrowest screens', async ({ page }) => {
    await page.setViewportSize({ width: 340, height: 700 });
    await page.goto('/');
    const menu = page.locator('#site-menu');
    await expect(page.locator('.nav-github')).toBeHidden();
    await page.getByRole('button', { name: 'Menu' }).click();
    await expect(menu.getByRole('link', { name: 'GitHub' })).toBeVisible();
  });
});

test('the catalog links to every skill page', async ({ page }) => {
  await page.goto('/skills');
  const links = page.locator('main a[href^="/skills/"]');
  const hrefs = new Set(await links.evaluateAll((elements) => elements.map((a) => a.getAttribute('href'))));
  expect([...hrefs].sort()).toEqual(pages.filter((p) => p.startsWith('/skills/')).sort());
  await page.locator('#part-ci summary').click();
  await page.locator('#part-ci').getByRole('link', { name: 'Full page for ci' }).click();
  await expect(page).toHaveURL('/skills/ci');
  await page.getByRole('navigation', { name: 'Breadcrumb' }).getByRole('link', { name: 'Skills' }).click();
  await expect(page).toHaveURL('/skills');
});

test.describe('copy buttons', () => {
  test('copy a command and announce it', async ({ page, context, browserName }) => {
    test.skip(browserName !== 'chromium', 'Clipboard permissions are Chromium-only in Playwright.');
    await context.grantPermissions(['clipboard-read', 'clipboard-write']);
    await page.goto('/');
    const command = page.locator('[data-command]').first();
    const button = command.getByRole('button');
    await expect(button).toBeVisible();
    const expected = await button.getAttribute('data-copy');
    await button.click();
    await expect(button).toHaveText('Copied');
    await expect(page.locator('#copy-status')).toHaveText('Copied to the clipboard.');
    expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(expected);
    await expect(button).toHaveText('Copy', { timeout: 5000 });
  });

  // The prompt ("$ ") must never be selected: pasted into a shell, it fails.
  const clipboards = {
    'refuses to write': () => Object.defineProperty(navigator, 'clipboard', { value: { writeText: () => Promise.reject(new Error('denied')) } }),
    'is missing, as on http': () => Object.defineProperty(navigator, 'clipboard', { value: undefined }),
  };
  for (const [situation, setUp] of Object.entries(clipboards)) {
    for (const path of ['/', '/skills/ci', '/start']) {
      test(`on ${path}, selects exactly the command when the clipboard ${situation}`, async ({ page }) => {
        await page.addInitScript(setUp);
        await page.goto(path);
        const button = page.locator('[data-command]').first().getByRole('button');
        await button.click();
        await expect(button).toHaveText(/^Press (Ctrl|Command)\+C$/);
        await expect(page.locator('#copy-status')).toHaveText(/^Copy failed\. The command is selected; press (Ctrl|Command)\+C to copy it\.$/);
        const selected = await page.evaluate(() => window.getSelection()?.toString());
        expect(selected).toBe(await button.getAttribute('data-copy'));
        expect(selected).not.toMatch(/^\$/);
      });
    }
  }

  test('every README shell block on Get started copies exactly what it shows', async ({ page }) => {
    await page.goto('/start');
    const boxes = page.locator('[data-command]');
    expect(await boxes.count()).toBeGreaterThanOrEqual(4);
    for (const box of await boxes.all()) {
      const button = box.getByRole('button');
      await expect(button).toBeVisible();
      const text = await box.locator('[data-copy-text]').innerText();
      expect(text.trim()).toBe((await button.getAttribute('data-copy'))?.trim());
    }
  });
});

test.describe('without JavaScript', () => {
  test.use({ javaScriptEnabled: false });

  test('commands are readable', async ({ page }) => {
    await page.goto('/');
    await expect(page.locator('[data-command]').first().locator('code')).toContainText('python3 install.py');
  });

  test('no page shows a button that would do nothing', async ({ page }) => {
    for (const path of pages) {
      await page.goto(path);
      await expect(page.getByRole('button'), path).toHaveCount(0);
    }
  });
});

test('no page puts a space before punctuation, or at either end of a link', () => {
  // JSX turns a line break between an element and the text after it into a space, which shows as
  // "ci , panel" or as an underlined space in a link. Code blocks keep their spaces.
  const patterns = [
    ['a space before punctuation', /<\/(?:a|code|strong|em|q|span)>\s+[,.;:)!?]/g],
    ['a space at the start of a link', /<a\b[^>]*>\s+</g],
    ['a space at the end of a link', />\s+<\/a>/g],
  ] as const;
  const problems: string[] = [];
  const files = readdirSync('dist', { recursive: true, encoding: 'utf8' }).filter((file) => file.endsWith('.html'));
  for (const file of files) {
    const html = readFileSync(path.join('dist', file), 'utf8').replace(/<pre\b[\s\S]*?<\/pre>/g, '');
    for (const [problem, pattern] of patterns) {
      for (const match of html.matchAll(pattern)) problems.push(`${file}: ${problem}: ${html.slice(Math.max(0, match.index - 60), match.index + match[0].length + 20)}`);
    }
    // The same in the text a reader sees, whatever markup sits around it, such as "77 lines : Delete"
    // from an expression on the next line of the template.
    const text = html
      .replace(/<(script|style|svg)\b[\s\S]*?<\/\1>/g, ' ')
      .replace(/<code\b[\s\S]*?<\/code>/g, 'x')
      .replace(/<[^>]+>/g, '')
      .replace(/&nbsp;|&#160;/g, ' ');
    for (const match of text.matchAll(/\S[ \t\n]+[,.;:!?](?=\s|$)/g)) {
      problems.push(`${file}: a space before punctuation in the text: ${text.slice(Math.max(0, match.index - 60), match.index + match[0].length + 20)}`);
    }
  }
  expect(files.length).toBeGreaterThan(20);
  expect(problems).toEqual([]);
});

test.describe('nothing moves when the scripts arrive', () => {
  // Script-only controls (Copy, the filters and the syntax switch) are in place from the first
  // paint; CSS hides them when scripting is off. A control revealed by script would push the page
  // down, and on phones a Copy button sits under its command. Holding the scripts back makes any
  // such shift land after the first paint, where the browser counts it.
  test.use({ viewport: { width: 390, height: 844 } });
  for (const path of ['/', '/skills', '/skills/ci', '/start']) {
    test(`on ${path} at 390px`, async ({ page }) => {
      await page.route(/\.js$/, async (route) => {
        await new Promise((resolve) => setTimeout(resolve, 600));
        await route.continue();
      });
      await page.addInitScript(() => {
        const shifts: number[] = [];
        (window as unknown as { shifts: number[] }).shifts = shifts;
        new PerformanceObserver((list) => {
          for (const entry of list.getEntries() as (PerformanceEntry & { value: number; hadRecentInput: boolean })[]) {
            if (!entry.hadRecentInput) shifts.push(entry.value);
          }
        }).observe({ type: 'layout-shift', buffered: true });
      });
      await page.goto(path, { waitUntil: 'networkidle' });
      await expect(page.locator('[data-command] .copy-button[data-ready="true"]').first()).toBeAttached();
      const total = await page.evaluate(() => (window as unknown as { shifts: number[] }).shifts.reduce((sum, value) => sum + value, 0));
      expect(total).toBeLessThan(0.005);
    });
  }
});

test.describe('when the scripts fail to load', () => {
  // Script-only controls stay invisible until a script wires them, so a blocked or failed script
  // leaves no button that does nothing.
  for (const path of ['/', '/skills', '/skills/ci', '/start', '/trust']) {
    test(`${path} shows no button`, async ({ page }) => {
      await page.route(/\/_astro\/.*\.js$/, (route) => route.abort());
      await page.goto(path);
      await expect(page.locator('.copy-button').first()).toBeAttached();
      await expect(page.getByRole('button')).toHaveCount(0);
      for (const control of await page.locator('.copy-button, .parts-bar').all()) await expect(control).toBeHidden();
    });
  }
});

test.describe('small screens', () => {
  test.use({ viewport: { width: 320, height: 640 } });

  for (const path of pages) {
    test(`${path} shows every command whole at 320px, and never splits a flag or a short code`, async ({ page }) => {
      await page.goto(path);
      await page.evaluate(() => document.querySelectorAll('details').forEach((details) => (details.open = true)));
      const problems = await page.evaluate(() => {
        const found: string[] = [];
        // A wrapping command shows all of itself: nothing scrolls out of sight.
        for (const pre of document.querySelectorAll<HTMLElement>('.command[data-wrap] pre')) {
          if (pre.offsetParent !== null && pre.scrollWidth > pre.clientWidth + 1) found.push(`scrolls: ${pre.textContent?.slice(0, 60)}`);
        }
        // Each unbreakable piece, and each short inline code, sits on one line. (A piece that starts
        // a paragraph styled with ::first-letter has two boxes on the same line, which is fine.)
        for (const piece of document.querySelectorAll<HTMLElement>('.nw, :not(pre) > code:not(.code-breaks)')) {
          const lines = new Set([...piece.getClientRects()].map((rect) => Math.round(rect.top)));
          if (lines.size > 1) found.push(`split: ${piece.textContent}`);
        }
        return found;
      });
      expect(problems).toEqual([]);
    });
  }

  const overflow = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);

  for (const path of pages) {
    test(`${path} has no sideways scrolling at 320px, as loaded or with every disclosure open`, async ({ page }) => {
      await page.goto(path);
      expect(await overflow(page), 'as loaded').toBeLessThanOrEqual(0);
      await page.evaluate(() => document.querySelectorAll('details').forEach((details) => (details.open = true)));
      expect(await overflow(page), 'with every disclosure open').toBeLessThanOrEqual(0);
    });
  }

  test('the home page stays 320px wide whichever run or stopping point is chosen', async ({ page }) => {
    await page.goto('/');
    for (const tab of await page.getByRole('tab').all()) {
      await tab.click();
      expect(await overflow(page), await tab.innerText()).toBeLessThanOrEqual(0);
    }
    for (const stop of await page.locator('.stop-option').all()) {
      await stop.click();
      expect(await overflow(page), await stop.innerText()).toBeLessThanOrEqual(0);
    }
  });
});
