import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';
import { sitemapPages } from './pages.ts';

const pages = sitemapPages();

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

test('the sitemap lists the home page, the catalog and all 17 skills', () => {
  expect(pages).toContain('/');
  expect(pages).toContain('/skills');
  expect(pages.filter((page) => page.startsWith('/skills/'))).toHaveLength(17);
});

for (const path of pages) {
  test(`${path} loads cleanly and passes axe`, async ({ page }) => {
    const problems = collectProblems(page);
    const response = await page.goto(path);
    expect(response?.status()).toBe(200);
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
    ['Install', '/install'],
    ['Trust', '/trust'],
    ['About', '/about'],
  ] as const) {
    await nav.getByRole('link', { name, exact: true }).click();
    await expect(page).toHaveURL(path);
    await expect(nav.getByRole('link', { name, exact: true })).toHaveAttribute('aria-current', 'page');
  }
  await page.goto('/skills/ci');
  await expect(nav.getByRole('link', { name: 'Skills', exact: true })).toHaveAttribute('aria-current', 'true');
});

test('the catalog links to every skill page', async ({ page }) => {
  await page.goto('/skills');
  const links = page.locator('main a[href^="/skills/"]');
  const hrefs = new Set(await links.evaluateAll((elements) => elements.map((a) => a.getAttribute('href'))));
  expect([...hrefs].sort()).toEqual(pages.filter((p) => p.startsWith('/skills/')).sort());
  await page.getByRole('link', { name: 'ci', exact: true }).click();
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
    await expect(page.getByRole('status')).toHaveText('Copied to the clipboard.');
    expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(expected);
    await expect(button).toHaveText('Copy', { timeout: 5000 });
  });

  test('select the command when the clipboard is unavailable', async ({ page }) => {
    await page.addInitScript(() => {
      Object.defineProperty(navigator, 'clipboard', {
        value: { writeText: () => Promise.reject(new Error('denied')) },
      });
    });
    await page.goto('/install');
    const command = page.locator('[data-command]').first();
    const button = command.getByRole('button');
    await button.click();
    await expect(button).toHaveText('Press Ctrl+C');
    const selected = await page.evaluate(() => window.getSelection()?.toString());
    expect(selected?.trim()).toBe((await button.getAttribute('data-copy'))?.trim());
  });

  test('every README shell block on the install page has a working button', async ({ page }) => {
    await page.goto('/install');
    const buttons = page.locator('[data-command] button');
    expect(await buttons.count()).toBeGreaterThanOrEqual(4);
    for (const button of await buttons.all()) {
      await expect(button).toBeVisible();
      const text = await button.locator('xpath=..').locator('code').innerText();
      expect(text.replace(/^\$ /, '').trim()).toBe((await button.getAttribute('data-copy'))?.trim());
    }
  });
});

test.describe('without JavaScript', () => {
  test.use({ javaScriptEnabled: false });

  test('commands are readable and no dead buttons show', async ({ page }) => {
    await page.goto('/');
    const command = page.locator('[data-command]').first();
    await expect(command.locator('code')).toContainText('python3 install.py');
    await expect(command.getByRole('button')).toBeHidden();
  });
});

test.describe('small screens', () => {
  test.use({ viewport: { width: 320, height: 640 } });

  for (const path of pages) {
    test(`${path} has no sideways scrolling at 320px`, async ({ page }) => {
      await page.goto(path);
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      expect(overflow).toBeLessThanOrEqual(0);
    });
  }
});
