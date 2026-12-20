import { readFileSync } from 'node:fs';
import { expect, test, type Page } from '@playwright/test';
import { parse } from 'yaml';
import type { DemoConfig } from '../../src/lib/demos.ts';

type Entry = DemoConfig['demos'][number];
const demos = (parse(readFileSync('src/data/demos.yaml', 'utf8')) as DemoConfig).demos;
const first = demos[0] as Entry;
const second = demos[1] as Entry;
const last = demos.at(-1) as Entry;
const stepCount = (folder: string) => (JSON.parse(readFileSync(`src/data/demos/${folder}/steps.json`, 'utf8')) as unknown[]).length;

/** Every tab says whether it is selected, and only the selected one is in the Tab order. */
async function expectSelected(page: Page, selected: Entry) {
  for (const demo of demos) {
    const tab = page.getByRole('tab', { name: demo.title });
    const isSelected = demo.id === selected.id;
    await expect(tab).toHaveAttribute('aria-selected', String(isSelected));
    await expect(tab).toHaveAttribute('tabindex', isSelected ? '0' : '-1');
    if (isSelected) await expect(page.locator(`#panel-${demo.id}`)).toBeVisible();
    else await expect(page.locator(`#panel-${demo.id}`)).toBeHidden();
  }
}

test.describe('recorded runs on the home page', () => {
  test('tabs switch runs with the mouse', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByRole('tablist', { name: 'Recorded runs' }).getByRole('tab')).toHaveCount(demos.length);
    await expect(page.getByRole('tabpanel')).toHaveCount(1);
    await expectSelected(page, first);
    await page.getByRole('tab', { name: second.title }).click();
    await expectSelected(page, second);
  });

  test('tabs follow the arrow keys, wrapping at both ends, and Home and End', async ({ page }) => {
    await page.goto('/');
    await page.getByRole('tab', { name: first.title }).focus();
    await page.keyboard.press('ArrowLeft');
    await expect(page.getByRole('tab', { name: last.title })).toBeFocused();
    await expectSelected(page, last);
    await page.keyboard.press('ArrowRight');
    await expect(page.getByRole('tab', { name: first.title })).toBeFocused();
    await expectSelected(page, first);
    await page.keyboard.press('End');
    await expectSelected(page, last);
    await page.keyboard.press('Home');
    await expectSelected(page, first);
    // Tab leaves the tab list for the selected run.
    await page.keyboard.press('Tab');
    await expect(page.locator(`#panel-${first.id}`)).toBeFocused();
  });

  test('a run starts with its first step and plays the rest on request', async ({ page }) => {
    await page.clock.install();
    await page.goto('/');
    await page.clock.pauseAt(Date.now() + 1000);
    const demo = page.locator(`[data-demo="${first.id}"]`);
    const steps = demo.locator('[data-step]');
    const status = demo.locator('[data-demo-status]');
    await expect(steps.filter({ visible: true })).toHaveCount(1);
    await expect(demo.locator('[data-demo-report]')).toBeHidden();
    await demo.getByRole('button', { name: 'Play the run' }).click();
    await page.clock.runFor(4000);
    expect(await steps.filter({ visible: true }).count()).toBeGreaterThan(1);
    await demo.getByRole('button', { name: 'Pause' }).click();
    const paused = await steps.filter({ visible: true }).count();
    await expect(status).toHaveText(`Paused at step ${paused} of ${first.highlights.length}.`);
    await page.clock.runFor(10000);
    await expect(steps.filter({ visible: true })).toHaveCount(paused);
    await demo.getByRole('button', { name: 'Resume' }).click();
    await page.clock.runFor(120000);
    await expect(steps.filter({ visible: true })).toHaveCount(first.highlights.length);
    await expect(demo.locator('[data-demo-report]')).toBeVisible();
    await expect(status).toHaveText('Finished. The report is below the steps.');
    await demo.getByRole('button', { name: 'Play again' }).click();
    await expect(steps.filter({ visible: true })).toHaveCount(1);
    await expect(demo.locator('[data-demo-report]')).toBeHidden();
    await expect(demo.getByRole('button', { name: 'Pause' })).toBeVisible();
  });

  test('show every step at once, keeping keyboard focus in the player', async ({ page }) => {
    await page.goto('/');
    const demo = page.locator(`[data-demo="${first.id}"]`);
    await demo.getByRole('button', { name: 'Show every step' }).focus();
    await page.keyboard.press('Enter');
    await expect(demo.locator('[data-step]').filter({ visible: true })).toHaveCount(first.highlights.length);
    await expect(demo.locator('[data-demo-report]')).toBeVisible();
    await expect(demo.getByRole('button', { name: 'Show every step' })).toBeHidden();
    await expect(demo.getByRole('button', { name: 'Play again' })).toBeFocused();
    await expect(demo.locator('[data-demo-status]')).toHaveText(`Showing all ${first.highlights.length} steps and the report.`);
  });

  test('switching tabs stops a run that is playing', async ({ page }) => {
    await page.clock.install();
    await page.goto('/');
    await page.clock.pauseAt(Date.now() + 1000);
    const demo = page.locator(`[data-demo="${first.id}"]`);
    await demo.getByRole('button', { name: 'Play the run' }).click();
    await page.clock.runFor(4000);
    await page.getByRole('tab', { name: second.title }).click();
    await page.getByRole('tab', { name: first.title }).click();
    await expect(demo.getByRole('button', { name: 'Resume' })).toBeVisible();
  });

  test('hiding the browser tab pauses a run', async ({ page }) => {
    await page.clock.install();
    await page.goto('/');
    await page.clock.pauseAt(Date.now() + 1000);
    const demo = page.locator(`[data-demo="${first.id}"]`);
    await demo.getByRole('button', { name: 'Play the run' }).click();
    await page.clock.runFor(4000);
    await page.evaluate(() => {
      Object.defineProperty(document, 'hidden', { configurable: true, get: () => true });
      document.dispatchEvent(new Event('visibilitychange'));
    });
    await expect(demo.getByRole('button', { name: 'Resume' })).toBeVisible();
  });
});

test.describe('recorded runs without JavaScript', () => {
  test.use({ javaScriptEnabled: false });

  test('every run, step and report on the home page is readable', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByRole('tablist')).toBeHidden();
    for (const demo of demos) {
      const run = page.locator(`[data-demo="${demo.id}"]`);
      await expect(run.locator('[data-step]').filter({ visible: true })).toHaveCount(demo.highlights.length);
      await expect(run.locator('[data-demo-report]')).toBeVisible();
      await expect(run.locator('[data-demo-controls]')).toBeHidden();
    }
  });
});

for (const demo of demos) {
  test(`/demos/${demo.id} shows every recorded step and every caveat`, async ({ page }) => {
    await page.goto(`/demos/${demo.id}`);
    await expect(page.locator('[data-step]')).toHaveCount(stepCount(demo.folder));
    await expect(page.locator('[data-demo-report]')).toBeVisible();
    const about = page.locator('section', { has: page.getByRole('heading', { name: 'About this recording' }) });
    for (const caveat of demo.caveats) {
      // The caveat is Markdown; compare its words without code-span backticks.
      await expect(about).toContainText(caveat.text.replaceAll('`', ''));
    }
  });
}
