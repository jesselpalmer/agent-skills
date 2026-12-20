import { test } from '@playwright/test';

/**
 * Full-page screenshots of the main pages at three widths, for design review. They are saved as
 * files, not compared, so they never fail a run. Run with: npm run screenshots
 */
const viewports = [
  { name: 'desktop', width: 1440, height: 900 },
  { name: 'tablet', width: 834, height: 1194 },
  { name: 'mobile', width: 390, height: 844 },
];
const paths = ['/', '/skills', '/skills/ci', '/install', '/trust', '/about', '/demos/ci'];

test.skip(!process.env['SCREENSHOTS'], 'Set SCREENSHOTS=1 to save screenshots.');

for (const viewport of viewports) {
  for (const path of paths) {
    test(`${viewport.name} ${path}`, async ({ browser }) => {
      const context = await browser.newContext({
        viewport: { width: viewport.width, height: viewport.height },
        deviceScaleFactor: 2,
        reducedMotion: 'reduce',
      });
      const page = await context.newPage();
      await page.goto(path);
      const name = path === '/' ? 'home' : path.slice(1).replaceAll('/', '-');
      await page.screenshot({ path: `screenshots/${viewport.name}/${name}.png`, fullPage: true });
      await context.close();
    });
  }
}
