import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import path from 'node:path';
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Locator, type Page } from '@playwright/test';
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
  test(`${path} loads cleanly and passes axe`, { tag: '@engines' }, async ({ page }) => {
    const problems = collectProblems(page);
    const response = await page.goto(path);
    expect(response?.status()).toBe(200);
    // Anything after it, such as a script a page put outside its layout, is invalid HTML.
    expect((await response?.text())?.trimEnd()).toMatch(/<\/html>$/);
    await expect(page.locator('h1')).toHaveCount(1);
    await expect(page).toHaveTitle(/Codepail/);
    const canonical = await page.locator('link[rel="canonical"]').getAttribute('href');
    expect(canonical).toBe(new URL(path, 'https://codepail.dev').href);
    // The HTML page is the one search engines index; only its Markdown copy is kept out.
    expect(response?.headers()['x-robots-tag'] ?? '').not.toMatch(/noindex|none/);
    await expect(page.locator('meta[name="robots"][content*="noindex"], meta[name="robots"][content*="none"]')).toHaveCount(0);
    expect(problems).toEqual([]);
  });

  for (const colorScheme of ['light', 'dark'] as const) {
    test(`${path} passes axe in the ${colorScheme} theme, with every disclosure open`, async ({ page }) => {
      await page.emulateMedia({ colorScheme });
      await page.goto(path);
      await page.evaluate(() => document.querySelectorAll('details').forEach((details) => (details.open = true)));
      const results = await new AxeBuilder({ page })
        .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice'])
        .analyze();
      expect(results.violations.map((v) => `${v.id}: ${v.help} (${v.nodes.map((n) => n.target.join(' ')).join(', ')})`)).toEqual([]);
    });
  }

  test(`${path} announces its Markdown copy, which is served as Markdown`, async ({ page, request }) => {
    await page.goto(path);
    const href = await page.locator('link[rel="alternate"][type="text/markdown"]').getAttribute('href');
    expect(href).toBe(path === '/' ? '/index.md' : `${path}.md`);
    const response = await request.get(href ?? '');
    expect(response.status()).toBe(200);
    expect(response.headers()['content-type']).toBe('text/markdown; charset=utf-8');
    expect(response.headers()['x-robots-tag']).toBe('noindex');
    const text = await response.text();
    const canonical = await page.locator('link[rel="canonical"]').getAttribute('href');
    expect(text).toMatch(/^---\ntitle: ".+"\ndescription: ".+"\nurl: \S+\n---\n\n/);
    expect(text).toContain(`\nurl: ${canonical}\n`);
    // The copy has the page's main heading, as a heading of its own.
    const heading = (await page.locator('h1').innerText()).replace(/\s+/g, ' ').trim();
    expect(text.split('\n')).toContain(`# ${heading}`);
  });
}

// Readers who ask their system for more contrast get stronger values in both themes (site.css).
// A pair swapped there would fail only for them.
for (const path of ['/', '/skills', '/skills/ci', '/start', '/trust', '/runs/ci']) {
  for (const colorScheme of ['light', 'dark'] as const) {
    test(`${path} passes axe in the ${colorScheme} theme with more contrast`, async ({ page }) => {
      await page.emulateMedia({ colorScheme, contrast: 'more' });
      await page.goto(path);
      // The stronger values are in use: secondary text takes the text color.
      const [quiet, text] = await page.evaluate(() => [document.querySelector('.quiet'), document.body].map((element) => (element === null ? 'none' : getComputedStyle(element).color)));
      expect(quiet).toBe(text);
      await page.evaluate(() => document.querySelectorAll('details').forEach((details) => (details.open = true)));
      const results = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice']).analyze();
      expect(results.violations.map((v) => `${v.id}: ${v.help} (${v.nodes.map((n) => n.target.join(' ')).join(', ')})`)).toEqual([]);
    });
  }
}

// The light logo is oxide, 1.7:1 on the dark page, so the dark theme shows the brand's dark logo.
// axe does not measure a drawing, so nothing else would notice the wrong one.
test('the dark theme shows the dark logo, and the light theme and print show the light one', async ({ page }) => {
  await page.goto('/');
  const light = page.locator('.brand .on-light');
  const dark = page.locator('.brand .on-dark');
  await page.emulateMedia({ colorScheme: 'dark' });
  await expect(dark).toBeVisible();
  await expect(light).toBeHidden();
  await page.emulateMedia({ colorScheme: 'light' });
  await expect(light).toBeVisible();
  await expect(dark).toBeHidden();
  await page.emulateMedia({ media: 'print', colorScheme: 'dark' });
  await expect(light).toBeVisible();
  await expect(dark).toBeHidden();
});

test('a stopping point marks the stops a run passes, also in forced colors', async ({ page }) => {
  await page.emulateMedia({ forcedColors: 'active' });
  await page.goto('/');
  const stops = page.locator('#control .stop');
  await stops.filter({ has: page.locator('input[value="leave-open"]') }).click();
  const fill = await stops.evaluateAll((labels) => labels.map((label) => getComputedStyle(label.querySelector('input') as Element).backgroundColor));
  // Stops 1 and 2 are passed, stop 3 is chosen, stop 4 is not reached: three looks.
  expect(fill[0]).toBe(fill[1]);
  expect(new Set([fill[1], fill[2], fill[3]]).size).toBe(3);
  // The stops keep their own colors (forced-color-adjust: none), so the focus ring needs a system
  // color: a reader moving between stops with the keyboard sees it in CanvasText.
  await stops.locator('input[value="leave-open"]').focus();
  await page.keyboard.press('ArrowRight');
  const ring = await page.evaluate(() => {
    const input = document.activeElement as HTMLInputElement;
    const probe = document.body.appendChild(document.createElement('span'));
    probe.style.cssText = 'forced-color-adjust: none; color: CanvasText';
    const canvasText = getComputedStyle(probe).color;
    probe.remove();
    const style = getComputedStyle(input);
    return { stop: input.value, visible: input.matches(':focus-visible'), line: style.outlineStyle, color: style.outlineColor, canvasText };
  });
  expect(ring.stop).not.toBe('leave-open');
  expect(ring.visible).toBe(true);
  expect(ring.line).toBe('solid');
  expect(ring.color).toBe(ring.canvasText);
});

test.describe('blocks that scroll sideways', () => {
  for (const width of [1280, 320]) {
    test(`are tab stops with a name at ${width}px, and blocks that fit are not, also once opened`, async ({ page }) => {
      await page.setViewportSize({ width, height: 800 });
      const settle = () =>
        page.evaluate(async () => {
          await document.fonts.ready;
          await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
        });
      /** Each visible block that is marked wrongly, and how many visible blocks scroll. */
      const look = () =>
        page.evaluate(() => {
          const shown = [...document.querySelectorAll<HTMLElement>('pre[data-name]')].filter((pre) => pre.checkVisibility());
          const wrong = shown.flatMap((pre) => {
            const scrolls = pre.scrollWidth > pre.clientWidth + 1;
            const named = pre.getAttribute('tabindex') === '0' && pre.getAttribute('role') === 'region' && pre.getAttribute('aria-label') === pre.dataset['name'];
            const plain = !pre.hasAttribute('tabindex') && !pre.hasAttribute('role') && !pre.hasAttribute('aria-label');
            if (scrolls ? named : plain) return [];
            return [`${scrolls ? 'scrolls but is not a named tab stop' : 'fits but is a tab stop'}: ${pre.dataset['name']}`];
          });
          return { wrong, scrolling: shown.filter((pre) => pre.scrollWidth > pre.clientWidth + 1).length };
        });
      for (const path of ['/', '/start', '/runs/ci']) {
        await page.goto(path);
        await settle();
        expect((await look()).wrong, path).toEqual([]);
        // Blocks inside a closed disclosure are measured when it opens.
        await page.evaluate(() => document.querySelectorAll('details').forEach((details) => (details.open = true)));
        await settle();
        expect((await look()).wrong, `${path}, every disclosure open`).toEqual([]);
        // Whether the page's own commands are long enough to scroll depends on their text, so make
        // one that is: otherwise this test could pass without a block to check.
        const before = (await look()).scrolling;
        await page.evaluate(() => {
          const fits = [...document.querySelectorAll<HTMLElement>('pre[data-name]')].find((pre) => pre.checkVisibility() && pre.scrollWidth <= pre.clientWidth + 1);
          // A box, not text, since some blocks wrap their text.
          const wide = document.createElement('span');
          wide.style.cssText = 'display: inline-block; width: 3000px';
          fits?.append(wide);
          window.dispatchEvent(new Event('resize'));
        });
        await settle();
        const lengthened = await look();
        expect(lengthened.wrong, `${path}, with a longer block`).toEqual([]);
        expect(lengthened.scrolling, `${path}, with a longer block`).toBe(before + 1);
      }
    });
  }
});

test('agents find the site\'s files: llms.txt, llms-full.txt and the skills index, each served with its own type', async ({ request }) => {
  const llms = await request.get('/llms.txt');
  expect(llms.headers()['content-type']).toBe('text/plain; charset=utf-8');
  expect(llms.headers()['access-control-allow-origin']).toBe('*');
  const llmsText = await llms.text();
  expect(llmsText).toMatch(/^# Codepail\n\n> /);
  const full = await request.get('/llms-full.txt');
  expect(full.status()).toBe(200);
  expect(full.headers()['x-robots-tag']).toBe('noindex');
  // Each copy in it is under its title and address, the home page first, without its own front matter.
  const fullText = await full.text();
  const sources = [...fullText.matchAll(/^Source: (\S+)$/gm)].map((m) => m[1]);
  expect(sources[0]).toBe('https://codepail.dev/');
  expect([...fullText.matchAll(/^# .+\n\nSource: \S+$/gm)]).toHaveLength(sources.length);
  // They are the pages whose copies llms.txt lists outside its Optional section, in its order.
  const listed = [...(llmsText.split(/^## Optional$/m)[0] ?? '').matchAll(/^- \[[^\]]*\]\((https:\/\/codepail\.dev\/[^)]*)\.md\)/gm)].map((m) => (m[1] ?? '').replace(/\/index$/, '/'));
  expect(listed.length).toBeGreaterThan(1);
  expect(sources).toEqual(listed);
  expect(fullText).not.toMatch(/^title: "/m);
  const index = await request.get('/.well-known/agent-skills/index.json');
  expect(index.headers()['content-type']).toMatch(/^application\/json/);
  const skills = ((await index.json()) as { skills: { name: string; url: string; digest: string }[] }).skills;
  expect(skills.map((skill) => skill.name).sort()).toEqual([...skillFolders].sort());
  // Every archive, as served, is the one its digest names, or an agent refuses it.
  for (const skill of skills) {
    const archive = await request.get(new URL(skill.url, 'http://localhost/.well-known/agent-skills/').pathname);
    expect(archive.status(), skill.name).toBe(200);
    expect(archive.headers()['content-type']).toBe('application/gzip');
    expect(archive.headers()['access-control-allow-origin']).toBe('*');
    expect(`sha256:${createHash('sha256').update(await archive.body()).digest('hex')}`, skill.name).toBe(skill.digest);
  }
});

test('the 404 page has no Markdown copy', async ({ page }) => {
  await page.goto('/no-such-page');
  await expect(page.locator('link[rel="alternate"][type="text/markdown"]')).toHaveCount(0);
});

test("a build without the counters' IDs counts nothing and says nothing about counting", async ({ page }) => {
  const outside: string[] = [];
  page.on('request', (request) => {
    if (!request.url().startsWith('http://127.0.0.1')) outside.push(request.url());
  });
  await page.goto('/');
  await page.waitForLoadState('networkidle');
  await expect(page.locator('#analytics-settings')).toHaveCount(0);
  await expect(page.locator('.site-footer')).not.toContainText('Visits are counted');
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

test('the skip link is the first stop and moves focus to the content', { tag: '@engines' }, async ({ page }) => {
  await page.goto('/skills/ci');
  await page.keyboard.press('Tab');
  const skip = page.getByRole('link', { name: 'Skip to content' });
  await expect(skip).toBeFocused();
  await expect(skip).toBeVisible();
  await page.keyboard.press('Enter');
  await expect(page.locator('main')).toBeFocused();
});

test('the main navigation reaches every section and marks where you are', { tag: '@engines' }, async ({ page }) => {
  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Site' });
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

test.describe('the menu on narrow screens', { tag: '@engines' }, () => {
  test.use({ viewport: { width: 600, height: 800 } });

  test('opens from the Menu button, closes on Escape and on a link to this page', async ({ page }) => {
    await page.goto('/');
    const menu = page.locator('#site-nav');
    const button = page.getByRole('button', { name: 'Menu' });
    await expect(menu).toBeHidden();
    await expect(button).toHaveAttribute('aria-expanded', 'false');
    await button.click();
    await expect(button).toHaveAttribute('aria-expanded', 'true');
    await expect(menu.getByRole('link', { name: 'Get started' })).toBeVisible();
    // Escape closes it and, with focus inside, hands focus back to the button.
    await menu.getByRole('link', { name: 'Skills' }).focus();
    await page.keyboard.press('Escape');
    await expect(menu).toBeHidden();
    await expect(button).toBeFocused();
    await button.click();
    await menu.getByRole('link', { name: 'Runs' }).click();
    await expect(page).toHaveURL('/#runs');
    await expect(menu).toBeHidden();
  });

  test('closes when focus or a press moves outside it', async ({ page }) => {
    await page.goto('/');
    const menu = page.locator('#site-nav');
    const button = page.getByRole('button', { name: 'Menu' });
    await button.click();
    await expect(menu).toBeVisible();
    await page.mouse.click(300, 780);
    await expect(menu).toBeHidden();
    // From here on with the keys alone, on a fresh page: once a button has been clicked, WebKit
    // ignores Shift+Tab from it, on any page.
    await page.reload();
    await button.focus();
    await page.keyboard.press('Enter');
    await expect(menu).toBeVisible();
    // Back out of the menu, before its button, then forward out of it, past its last link.
    await page.keyboard.press('Shift+Tab');
    await expect(menu).toBeHidden();
    await button.focus();
    await page.keyboard.press('Enter');
    await expect(menu).toBeVisible();
    await menu.getByRole('link').filter({ visible: true }).last().focus();
    await page.keyboard.press('Tab');
    await expect(menu).toBeHidden();
  });

  test('is a plain list of links without JavaScript', async ({ browser }) => {
    const context = await browser.newContext({ javaScriptEnabled: false, viewport: { width: 600, height: 800 } });
    const page = await context.newPage();
    await page.goto('/');
    await expect(page.getByRole('button', { name: 'Menu' })).toBeHidden();
    await page.locator('#site-nav').getByRole('link', { name: 'Trust' }).click();
    await expect(page).toHaveURL('/trust');
    await context.close();
  });

  test('holds GitHub too on the narrowest screens', async ({ page }) => {
    await page.setViewportSize({ width: 340, height: 700 });
    await page.goto('/');
    await expect(page.locator('.bar-gh')).toBeHidden();
    await page.getByRole('button', { name: 'Menu' }).click();
    await expect(page.locator('#site-nav').getByRole('link', { name: /^GitHub/ })).toBeVisible();
  });
});

test('the catalog links to every skill page', async ({ page }) => {
  await page.goto('/skills');
  const links = page.locator('main a[href^="/skills/"]');
  const hrefs = new Set(await links.evaluateAll((elements) => elements.map((a) => a.getAttribute('href'))));
  expect([...hrefs].sort()).toEqual(pages.filter((p) => p.startsWith('/skills/')).sort());
  await page.locator('#part-ci summary').click();
  await page.locator('#part-ci').getByRole('link', { name: /^Full page for ci/ }).click();
  await expect(page).toHaveURL('/skills/ci');
});

/** What a Copy button copies: its text, or the form of the prompt it points to that shows. */
const copiedText = (button: Locator) =>
  button.evaluate((element) => {
    const from = element.getAttribute('data-copy-from');
    if (from === null) return element.getAttribute('data-copy') ?? '';
    const source = document.getElementById(from);
    const shown = [...(source?.querySelectorAll('.syn') ?? [])].find((form) => getComputedStyle(form).display !== 'none') ?? source;
    return shown?.textContent?.trim() ?? '';
  });

test.describe('copy buttons', () => {
  test('copy a command and announce it', async ({ page, context, browserName }) => {
    test.skip(browserName !== 'chromium', 'Clipboard permissions are Chromium-only in Playwright.');
    await context.grantPermissions(['clipboard-read', 'clipboard-write']);
    await page.goto('/');
    const button = page.locator('button.copy').first();
    await expect(button).toBeVisible();
    const expected = await copiedText(button);
    await button.click();
    await expect(button).toHaveText('Copied');
    await expect(page.locator('#site-live')).toHaveText('Copied to the clipboard.');
    expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(expected);
    await expect(button).toHaveText('Copy', { timeout: 5000 });
  });

  test('every Copy button and every block that can scroll has its own name, on every page', async ({ page }) => {
    const repeated = (names: (string | null)[]) => names.filter((name, i) => names.indexOf(name) !== i);
    for (const path of pages) {
      await page.goto(path);
      const labels = await page.locator('button.copy').evaluateAll((buttons) => buttons.map((b) => b.getAttribute('aria-label')));
      if (['/', '/skills', '/skills/deliver', '/start', '/trust', '/runs/panel'].includes(path)) expect(labels.length, path).toBeGreaterThan(0);
      expect(repeated(labels), path).toEqual([]);
      // A block that scrolls sideways is a named region a screen reader lists: two with one name can't be told apart.
      const blocks = await page.locator('[data-name]').evaluateAll((all) => all.map((b) => b.getAttribute('data-name')));
      expect(repeated(blocks), path).toEqual([]);
    }
  });

  // The prompt ("$ ") must never be selected: pasted into a shell, it fails.
  const clipboards = {
    'refuses to write': () => Object.defineProperty(navigator, 'clipboard', { value: { writeText: () => Promise.reject(new Error('denied')) } }),
    'is missing, as on http': () => Object.defineProperty(navigator, 'clipboard', { value: undefined }),
  };
  for (const [situation, setUp] of Object.entries(clipboards)) {
    for (const path of ['/', '/skills/ci', '/start']) {
      test(`on ${path}, selects exactly the command when the clipboard ${situation}`, { tag: '@engines' }, async ({ page }) => {
        await page.addInitScript(setUp);
        await page.goto(path);
        const button = page.locator('button.copy').filter({ visible: true }).first();
        await button.click();
        await expect(button).toHaveText(/^Press (Ctrl\+C|⌘C)$/);
        await expect(page.locator('#site-live')).toHaveText(/^Could not copy\. The text is selected; press (Ctrl\+C|⌘C) to copy it\.$/);
        const selected = await page.evaluate(() => window.getSelection()?.toString());
        expect(selected?.trim()).toBe((await copiedText(button)).trim());
        expect(selected).not.toMatch(/^\$ /m);
      });
    }
  }

  test('every README shell block on Get started copies exactly what it shows', async ({ page }) => {
    await page.goto('/start');
    const blocks = page.locator('.md .block.cmd');
    expect(await blocks.count()).toBeGreaterThanOrEqual(3);
    for (const block of await blocks.all()) {
      const button = block.getByRole('button');
      await expect(button).toBeVisible();
      // Its text, not innerText, which counts the end of a line's box and the newline in it as two.
      const shown = ((await block.locator('pre').textContent()) ?? '').replace(/^\$ /gm, '').trim();
      expect(shown).toBe((await button.getAttribute('data-copy'))?.trim());
    }
  });
});

test.describe('without JavaScript', () => {
  test.use({ javaScriptEnabled: false });

  test('commands are readable', async ({ page }) => {
    await page.goto('/');
    await expect(page.locator('.proc pre').first()).toContainText('python3 install.py --dry-run');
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
      await expect(page.locator('button.copy[data-ready]').first()).toBeAttached();
      const total = await page.evaluate(() => (window as unknown as { shifts: number[] }).shifts.reduce((sum, value) => sum + value, 0));
      expect(total).toBeLessThan(0.005);
    });
  }
});

test.describe('when the scripts fail to load', () => {
  test('the home page goes back to its layout without scripts: every run shows, and so does the navigation on a phone', { tag: '@engines' }, async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 800 });
    await page.route(/\/_astro\/.*\.js$/, (route) => route.abort());
    await page.goto('/');
    // The head script marked the page as scripted; with no site script to finish the job, it takes that back.
    await expect(page.locator('html')).not.toHaveClass(/(^|\s)js(\s|$)/);
    const runs = page.locator('section.run');
    expect(await runs.count()).toBeGreaterThan(1);
    for (const run of await runs.all()) await expect(run).toBeVisible();
    await expect(page.locator('#site-nav').getByRole('link', { name: 'Get started' })).toBeVisible();
    await expect(page.locator('.menu-btn')).toBeHidden();
  });

  // The reach filter is set up after the tabs have hidden every run but the first, and the blocks
  // that scroll are marked last, just before the page starts listening.
  for (const [step, failing] of [['the reach filter', '.parts-wrap'], ['marking blocks that scroll', 'pre[data-name]']] as const) {
    test(`the home page goes back to its layout without scripts when a step of the script fails: ${step}`, async ({ page }) => {
      await page.addInitScript((selectorThatFails) => {
        const original = Document.prototype.querySelectorAll;
        let failed = false;
        Document.prototype.querySelectorAll = function (this: Document, selector: string) {
          // Once a step has failed, marking the blocks that scroll fails too, so a fit that runs
          // after the page fell back shows up as a second error.
          if (selector === selectorThatFails || (failed && selector === 'pre[data-name]')) {
            failed = true;
            throw new Error('A step of the script fails, for this test.');
          }
          return original.call(this, selector);
        } as typeof original;
      }, failing);
      const problems = collectProblems(page);
      await page.goto('/');
      await expect(page.locator('html')).not.toHaveClass(/(^|\s)js(\s|$)/);
      await expect(page.locator('html')).not.toHaveAttribute('data-enhanced');
      const runs = page.locator('section.run');
      expect(await runs.count()).toBeGreaterThan(1);
      for (const run of await runs.all()) await expect(run).toBeVisible();
      await expect(page.locator('.tabs')).toBeHidden();
      expect(problems.join('\n')).toContain('The page could not be enhanced');
      // Each run is a section under its own heading again, not a tab panel named by a hidden tab.
      await expect(page.locator('[role="tabpanel"]')).toHaveCount(0);
      for (const run of await runs.all()) await expect(run).toHaveAttribute('aria-labelledby', `${await run.getAttribute('id')}-h`);
      // Selecting the first tab queued a fit for the next frame. It finds the page fallen back and
      // does nothing, so the one failure is the only error.
      await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))));
      expect(problems, problems.join('\n')).toHaveLength(1);
      // The listeners the steps before had added are off: the agent choice switches the prompts
      // as it does without scripts, and saves nothing.
      await page.locator('.proc .syn-in[value="name"]').check();
      await expect(page.locator('#cover-first')).toHaveText(/^Use the prune skill: /, { useInnerText: true });
      expect(await page.evaluate(() => localStorage.getItem('codepail-syntax'))).toBeNull();
      await expect(page.locator('html')).not.toHaveAttribute('data-syn');
    });
  }

  test('a form of prompt saved on an earlier visit gives way to the switch on the page', async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem('codepail-syntax', 'dollar'));
    await page.route(/\/_astro\/.*\.js$/, (route) => route.abort());
    await page.goto('/');
    await expect(page.locator('html')).not.toHaveClass(/(^|\s)js(\s|$)/);
    // The head script restored the saved choice, which only the site's script shows.
    await expect(page.locator('html')).toHaveAttribute('data-syn', 'dollar');
    await expect(page.locator('#cover-first')).toHaveText(/^\/prune\b/, { useInnerText: true });
    await page.locator('.proc .syn-in[value="name"]').check();
    await expect(page.locator('#cover-first')).toHaveText(/^Use the prune skill: /, { useInnerText: true });
    await expect(page.locator('.prompt .syn-dollar').filter({ visible: true })).toHaveCount(0);
  });

  // Script-only controls stay invisible until a script wires them, so a blocked or failed script
  // leaves no button that does nothing.
  for (const path of ['/', '/skills', '/skills/ci', '/start', '/trust']) {
    test(`${path} shows no button`, async ({ page }) => {
      await page.route(/\/_astro\/.*\.js$/, (route) => route.abort());
      await page.goto(path);
      await expect(page.locator('button.copy').first()).toBeAttached();
      await expect(page.getByRole('button')).toHaveCount(0);
      for (const control of await page.locator('button.copy, .tabs, .menu-btn').all()) await expect(control).toBeHidden();
    });
  }
});

/** Each pair of links whose tap areas overlap, with every disclosure open and the fonts in. */
async function tapOverlaps(page: Page): Promise<string[]> {
  await page.evaluate(async () => {
    document.querySelectorAll('details').forEach((details) => (details.open = true));
    await document.fonts.ready;
  });
  return page.evaluate(() => {
    const boxes = [...document.querySelectorAll<HTMLElement>('a[href]')]
      .filter((link) => !link.classList.contains('skip') && link.checkVisibility({ visibilityProperty: true }))
      .flatMap((link) => [...link.getClientRects()].map((rect) => ({ link, rect })));
    const found = new Set<string>();
    boxes.forEach((a, i) => {
      for (const b of boxes.slice(i + 1)) {
        if (a.link === b.link) continue;
        const width = Math.min(a.rect.right, b.rect.right) - Math.max(a.rect.left, b.rect.left);
        const height = Math.min(a.rect.bottom, b.rect.bottom) - Math.max(a.rect.top, b.rect.top);
        const name = (link: HTMLElement) => (link.textContent ?? '').replace(/\s+/g, ' ').trim().slice(0, 50);
        if (width > 1 && height > 1) found.add(`"${name(a.link)}" and "${name(b.link)}" overlap by ${Math.round(height)}px`);
      }
    });
    return [...found];
  });
}

// A coarse pointer grows tap areas at any width (.solo in site.css), where the page is laid out
// for a wide screen.
test.describe('a touch screen as wide as a tablet', () => {
  test.use({ viewport: { width: 1024, height: 768 }, hasTouch: true });

  for (const path of pages) {
    test(`${path} gives every link a tap area of its own at 1024px`, async ({ page }) => {
      await page.goto(path);
      expect(await page.evaluate(() => matchMedia('(pointer: coarse)').matches)).toBe(true);
      expect(await tapOverlaps(page)).toEqual([]);
    });
  }
});

// A code chip inside a sentence is drawn on a color of its own. Where the box under it has that
// color too, or the chip has no color at all, the chip disappears, which shows only in one theme
// or inside one kind of box. Code in a link is drawn as the link, with no chip.
test.describe('code chips', () => {
  for (const path of pages) {
    test(`${path} shows every code chip against the box under it, in both themes, with every disclosure open`, async ({ page }) => {
      await page.goto(path);
      await page.evaluate(() => document.querySelectorAll('details').forEach((details) => (details.open = true)));
      for (const colorScheme of ['light', 'dark'] as const) {
        await page.emulateMedia({ colorScheme });
        const { chips, sentences, bare, lost, linked } = await page.evaluate(() => {
          const none = (color: string) => color === 'transparent' || /^rgba\(.*,\s*0\)$/.test(color);
          const named = (code: HTMLElement) => `${code.textContent} in .${code.parentElement?.className ?? ''}`;
          const result = { chips: 0, sentences: 0, bare: [] as string[], lost: [] as string[], linked: [] as string[] };
          for (const code of document.querySelectorAll<HTMLElement>('code')) {
            if (code.getClientRects().length === 0) continue;
            const own = getComputedStyle(code).backgroundColor;
            // Code in a sentence or a table cell, where site.css gives code a chip, apart from code
            // set without one on purpose: in a block, a link or a prompt, and as a name in Fig. 1's
            // key, the band of stopping points, a quote's source line and the reach table.
            const inSentence =
              code.matches('p code, li code, dd code, figcaption code, td code') && code.closest('pre, a, .prompt, .key-skill, .band, .say-src, .reach-skills') === null;
            if (inSentence) result.sentences += 1;
            if (none(own)) {
              if (inSentence) result.bare.push(named(code));
              continue;
            }
            if (code.closest('a') !== null) result.linked.push(named(code));
            result.chips += 1;
            let under = code.parentElement;
            while (under !== null && none(getComputedStyle(under).backgroundColor)) under = under.parentElement;
            if (own === getComputedStyle(under ?? document.documentElement).backgroundColor) result.lost.push(named(code));
          }
          return result;
        });
        expect(bare, colorScheme).toEqual([]);
        expect(lost, colorScheme).toEqual([]);
        expect(linked, colorScheme).toEqual([]);
        // So the test can't pass by finding no chips on a page that has code in its sentences.
        if (sentences > 0) expect(chips, colorScheme).toBeGreaterThan(0);
      }
    });
  }
});

test('a filter count is dimmed, and full strength for readers who ask for more contrast', async ({ page }) => {
  await page.goto('/');
  const count = page.locator('.chip-n').first();
  await expect(count).toHaveCSS('opacity', '0.8');
  await page.emulateMedia({ contrast: 'more' });
  await expect(count).toHaveCSS('opacity', '1');
});

test("the About page's logo sits on enamel in the light theme and on the page's own iron in the dark one", async ({ page }) => {
  await page.goto('/about');
  /** A color as the page computes it, from a probe painted with it. */
  const computed = (value: string) =>
    page.evaluate((background) => {
      const probe = document.body.appendChild(document.createElement('div'));
      probe.style.background = background;
      const color = getComputedStyle(probe).backgroundColor;
      probe.remove();
      return color;
    }, value);
  const plate = page.locator('.logo-plate').first();
  await page.emulateMedia({ colorScheme: 'light' });
  await expect(plate).toHaveCSS('background-color', await computed('var(--enamel)'));
  await page.emulateMedia({ colorScheme: 'dark' });
  // Not the oxide-tinted surface, so the oxide logo tile never sits on an oxide tint.
  await expect(plate).toHaveCSS('background-color', await computed('var(--bg)'));
  expect(await computed('var(--bg)')).toBe(await computed('var(--iron)'));
  expect(await computed('var(--surface)')).not.toBe(await computed('var(--iron)'));
});

test('a prompt keeps its flags and hyphenated words on one line in each form an agent takes it in', async ({ page }) => {
  await page.goto('/skills/coverage');
  const prompt = page.locator('code.prompt').filter({ has: page.locator('.syn-slash .nw') }).first();
  const forms = prompt.locator('.syn');
  await expect(forms).toHaveCount(3);
  const kept = await forms.first().locator('.nw').allTextContents();
  expect(kept.length).toBeGreaterThan(0);
  for (const form of await forms.all()) {
    await expect(form.locator('.nw')).toHaveText(kept);
    for (const word of await form.locator('.nw').all()) await expect(word).toHaveCSS('white-space', 'nowrap');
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
        // A command or prompt to copy shows all of itself: nothing scrolls out of sight. (Recorded
        // output may scroll; a reader doesn't type it.)
        for (const box of document.querySelectorAll<HTMLElement>('.cmd pre, .proc pre, .prompt-line')) {
          if (box.offsetParent !== null && box.scrollWidth > box.clientWidth + 1) found.push(`scrolls: ${box.textContent?.slice(0, 60)}`);
        }
        // Each unbreakable piece, each short inline code and each skill name in a prompt sits on one
        // line. A prompt is a sentence, and wraps between its words.
        for (const piece of document.querySelectorAll<HTMLElement>('.nw, :not(pre) > code:not(.code-breaks, .prompt), .prompt b')) {
          const lines = new Set([...piece.getClientRects()].map((rect) => Math.round(rect.top)));
          if (lines.size > 1) found.push(`split: ${piece.textContent}`);
        }
        return found;
      });
      expect(problems).toEqual([]);
    });
  }

  // Below 1000 px a link alone in its line grows its tap area into the space around it (.solo in
  // site.css). Where two areas overlap, a tap meant for one opens the other.
  for (const path of pages) {
    test(`${path} gives every link a tap area of its own at 320px`, async ({ page }) => {
      await page.goto(path);
      expect(await tapOverlaps(page)).toEqual([]);
    });
  }

  const overflow = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);

  for (const path of pages) {
    test(`${path} has no sideways scrolling at 320px, as loaded or with every disclosure open`, { tag: '@engines' }, async ({ page }) => {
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
