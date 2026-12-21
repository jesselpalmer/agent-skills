import { gunzipSync } from 'node:zlib';
import { expect, test, type BrowserContext, type Page, type Request } from '@playwright/test';
import { STATCOUNTER_SCRIPT, type AnalyticsSettings } from '../../src/lib/analytics.ts';

/**
 * The visit counters, on dist-analytics/: the site built with made-up IDs
 * (scripts/build-analytics.mjs) and served as codepail.dev, so the browser enforces the production
 * Content-Security-Policy. Every request to another site is answered here or refused, so nothing
 * leaves the machine.
 */

/**
 * A stand-in for Statcounter's counter. It notes the settings the page gave it, then sends a hit
 * each way the real counter does: a beacon, a request for its settings and an image.
 */
const fakeCounter = `
  window.counterSaw = {
    project: window.sc_project,
    invisible: window.sc_invisible,
    security: window.sc_security,
    storage: window.sc_client_storage,
  };
  navigator.sendBeacon('https://c.statcounter.com/t.php?sc_project=' + window.sc_project, '');
  const request = new XMLHttpRequest();
  request.open('GET', 'https://c.statcounter.com/t.php?get_config=true');
  request.send();
  new Image().src = 'https://c.statcounter.com/t.php?sc_random=1';
`;
const gif = Buffer.from('R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw==', 'base64');

/** Answers the counters' requests and refuses any other request that would leave the machine. */
async function answerOutsideRequests(context: BrowserContext): Promise<Request[]> {
  const outside: Request[] = [];
  await context.route(/^https?:\/\/(?!127\.0\.0\.1[:/])/, async (route) => {
    const request = route.request();
    outside.push(request);
    const url = request.url();
    const cors = { 'access-control-allow-origin': request.headers()['origin'] ?? '*', 'access-control-allow-credentials': 'true' };
    if (request.method() === 'OPTIONS') {
      return route.fulfill({ status: 204, headers: { ...cors, 'access-control-allow-headers': '*', 'access-control-allow-methods': 'GET, POST' } });
    }
    if (url === STATCOUNTER_SCRIPT) return route.fulfill({ contentType: 'text/javascript', body: fakeCounter });
    if (url.startsWith('https://c.statcounter.com/')) return route.fulfill({ contentType: 'image/gif', body: gif, headers: cors });
    if (/^https:\/\/us(-assets)?\.i\.posthog\.com\//.test(url)) {
      return route.fulfill({ contentType: 'application/json', body: url.includes('/config') ? '{}' : '{"status":1}', headers: cors });
    }
    return route.abort();
  });
  return outside;
}

/** Console errors, script errors and Content-Security-Policy violations. */
async function watchProblems(page: Page): Promise<string[]> {
  const problems: string[] = [];
  page.on('console', (message) => {
    if (message.type() === 'error') problems.push(message.text());
  });
  page.on('pageerror', (error) => problems.push(error.message));
  await page.addInitScript(() => {
    document.addEventListener('securitypolicyviolation', (event) => {
      console.error(`CSP blocked ${event.blockedURI} (${event.violatedDirective})`);
    });
  });
  return problems;
}

const settingsOf = (page: Page) =>
  page.locator('#analytics-settings').evaluate((element) => JSON.parse(element.textContent ?? '') as AnalyticsSettings);

test.describe('with JavaScript', () => {
  test.beforeEach(async ({ page }) => {
    // PostHog sends nothing from a browser that says it is automated, as test browsers do: through
    // navigator.webdriver, and in Playwright's headless shell, which CI runs, through a
    // "HeadlessChrome" brand in navigator.userAgentData. Both are hidden here.
    await page.addInitScript(() => {
      Object.defineProperty(Navigator.prototype, 'webdriver', { get: () => false });
      const data = (globalThis as { NavigatorUAData?: { prototype: object } }).NavigatorUAData;
      const brands = data === undefined ? undefined : Object.getOwnPropertyDescriptor(data.prototype, 'brands')?.get;
      if (data === undefined || brands === undefined) return;
      Object.defineProperty(data.prototype, 'brands', {
        get(this: object) {
          return (brands.call(this) as { brand: string }[]).filter(({ brand }) => !/headless/i.test(brand));
        },
      });
    });
  });

  test('the page names its counters', async ({ page, context }) => {
    await answerOutsideRequests(context);
    await page.goto('/');
    expect(await settingsOf(page)).toEqual({
      posthog: { token: 'phc_codepailtestbuild', host: 'https://us.i.posthog.com' },
      statcounter: { project: '0', security: '00000000' },
    });
    await expect(page.locator('.foot-note').filter({ hasText: 'Visits' })).toHaveText('Visits are counted by Statcounter and PostHog.');
  });

  test("Statcounter's counter loads after the page, without cookies, and the policy lets its hits through", async ({ page, context }) => {
    const outside = await answerOutsideRequests(context);
    const problems = await watchProblems(page);
    await page.goto('/skills');
    await page.waitForFunction(() => 'counterSaw' in window);
    expect(await page.evaluate(() => (window as unknown as { counterSaw: unknown }).counterSaw)).toEqual({
      project: 0,
      invisible: 1,
      security: '00000000',
      storage: 'disabled',
    });
    // The counter is requested only once the page has finished loading.
    const timing = await page.evaluate((script) => {
      const [navigation] = performance.getEntriesByType('navigation') as PerformanceNavigationTiming[];
      const [counter] = performance.getEntriesByName(script);
      return { loaded: navigation?.loadEventEnd ?? Infinity, requested: counter?.startTime ?? -1 };
    }, STATCOUNTER_SCRIPT);
    expect(timing.requested).toBeGreaterThanOrEqual(timing.loaded);
    await expect.poll(() => outside.filter((request) => request.url().startsWith('https://c.statcounter.com/')).length).toBe(3);
    expect(problems).toEqual([]);
  });

  test('PostHog sends page views with a stored visitor ID, and the policy allows them', async ({ page, context }) => {
    const outside = await answerOutsideRequests(context);
    const problems = await watchProblems(page);
    const sent = page.waitForRequest((request) => request.url().startsWith('https://us.i.posthog.com/') && request.method() === 'POST');
    await page.goto('/start');
    const request = await sent;
    expect(request.url()).toMatch(/^https:\/\/us\.i\.posthog\.com\/(i\/v0\/)?e\//);
    const body = request.postDataBuffer() ?? Buffer.alloc(0);
    // PostHog gzips its batches when the browser can.
    const gzipped = body[0] === 0x1f && body[1] === 0x8b;
    const payload = JSON.parse((gzipped ? gunzipSync(body) : body).toString('utf8')) as { batch: { event: string; properties: object }[] };
    const pageview = payload.batch.find((event) => event.event === '$pageview');
    expect(pageview?.properties).toMatchObject({ $pathname: '/start' });
    // Not cookieless mode, whose events PostHog drops unless the project turns on Cookieless tracking.
    expect(pageview?.properties).not.toHaveProperty('$cookieless_mode');
    expect(pageview?.properties).not.toMatchObject({ distinct_id: '$posthog_cookieless' });
    expect(outside.map((request) => request.url())).toContain('https://us-assets.i.posthog.com/array/phc_codepailtestbuild/config');
    // PostHog keeps its visitor ID on this site only: a first-party cookie or local storage, nothing else.
    const cookies = (await context.cookies()).map((cookie) => cookie.name);
    const stored = await page.evaluate(() => Object.keys(localStorage));
    expect([...cookies, ...stored]).toContain('ph_phc_codepailtestbuild_posthog');
    expect(cookies.every((name) => name.startsWith('ph_'))).toBe(true);
    expect(problems).toEqual([]);
  });

  test('nothing goes to any other site', async ({ page, context }) => {
    const outside = await answerOutsideRequests(context);
    const sent = page.waitForRequest((request) => request.url().startsWith('https://us.i.posthog.com/') && request.method() === 'POST');
    await page.goto('/');
    await page.waitForFunction(() => 'counterSaw' in window);
    await sent;
    const counters = ['www.statcounter.com', 'c.statcounter.com', 'us.i.posthog.com', 'us-assets.i.posthog.com'];
    for (const request of outside) expect(counters, request.url()).toContain(new URL(request.url()).host);
  });
});

test.describe('without JavaScript', () => {
  test.use({ javaScriptEnabled: false });

  test('Statcounter counts the visit with its image, which takes no room on the page', async ({ page, context }) => {
    const outside = await answerOutsideRequests(context);
    const pixel = page.waitForRequest('https://c.statcounter.com/0/0/00000000/1/');
    await page.goto('/about');
    const request = await pixel;
    // The full address of the page, which the site's referrer policy would otherwise cut to its origin.
    expect(request.headers()['referer']).toMatch(/\/about$/);
    const footer = await page.locator('.site-footer').boundingBox();
    const height = await page.evaluate(() => document.documentElement.scrollHeight);
    expect(Math.round((footer?.y ?? 0) + (footer?.height ?? 0))).toBe(height);
    expect(outside.map((request) => new URL(request.url()).host)).toEqual(['c.statcounter.com']);
  });
});
