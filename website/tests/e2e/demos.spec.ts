import { readFileSync } from 'node:fs';
import { expect, test } from '@playwright/test';
import { parse } from 'yaml';

interface DemoConfig {
  id: string;
  folder: string;
  title: string;
  highlights: number[];
}
const demos = (parse(readFileSync('src/data/demos.yaml', 'utf8')) as { demos: DemoConfig[] }).demos;
const stepCount = (folder: string) => (JSON.parse(readFileSync(`src/data/demos/${folder}/steps.json`, 'utf8')) as unknown[]).length;

test.describe('recorded runs on the home page', () => {
  test('tabs switch runs with the mouse and the arrow keys', async ({ page }) => {
    await page.goto('/');
    const tabs = page.getByRole('tablist', { name: 'Recorded runs' }).getByRole('tab');
    await expect(tabs).toHaveCount(demos.length);
    const first = demos[0] as DemoConfig;
    const second = demos[1] as DemoConfig;
    await expect(page.getByRole('tabpanel')).toHaveCount(1);
    await expect(page.locator(`#panel-${first.id}`)).toBeVisible();
    await page.getByRole('tab', { name: second.title }).click();
    await expect(page.locator(`#panel-${second.id}`)).toBeVisible();
    await expect(page.locator(`#panel-${first.id}`)).toBeHidden();
    await page.keyboard.press('ArrowLeft');
    await expect(page.getByRole('tab', { name: first.title })).toBeFocused();
    await expect(page.locator(`#panel-${first.id}`)).toBeVisible();
    await page.keyboard.press('End');
    await expect(page.locator(`#panel-${(demos.at(-1) as DemoConfig).id}`)).toBeVisible();
  });

  test('a run starts with its first step and plays the rest on request', async ({ page }) => {
    await page.clock.install();
    await page.goto('/');
    const demo = page.locator(`[data-demo="${(demos[0] as DemoConfig).id}"]`);
    const steps = demo.locator('[data-step]');
    await expect(steps.filter({ visible: true })).toHaveCount(1);
    await expect(demo.locator('[data-demo-report]')).toBeHidden();
    await demo.getByRole('button', { name: 'Play the run' }).click();
    await page.clock.runFor(4000);
    expect(await steps.filter({ visible: true }).count()).toBeGreaterThan(1);
    await demo.getByRole('button', { name: 'Pause' }).click();
    const paused = await steps.filter({ visible: true }).count();
    await page.clock.runFor(10000);
    await expect(steps.filter({ visible: true })).toHaveCount(paused);
    await demo.getByRole('button', { name: 'Resume' }).click();
    await page.clock.runFor(120000);
    await expect(steps.filter({ visible: true })).toHaveCount((demos[0] as DemoConfig).highlights.length);
    await expect(demo.locator('[data-demo-report]')).toBeVisible();
    await expect(demo.getByRole('button', { name: 'Play again' })).toBeVisible();
  });

  test('show every step at once', async ({ page }) => {
    await page.goto('/');
    const demo = page.locator(`[data-demo="${(demos[0] as DemoConfig).id}"]`);
    await demo.getByRole('button', { name: 'Show every step' }).click();
    await expect(demo.locator('[data-step]').filter({ visible: true })).toHaveCount((demos[0] as DemoConfig).highlights.length);
    await expect(demo.locator('[data-demo-report]')).toBeVisible();
    await expect(demo.getByRole('button', { name: 'Show every step' })).toBeHidden();
  });

  test('switching tabs stops a run that is playing', async ({ page }) => {
    await page.clock.install();
    await page.goto('/');
    const first = demos[0] as DemoConfig;
    const demo = page.locator(`[data-demo="${first.id}"]`);
    await demo.getByRole('button', { name: 'Play the run' }).click();
    await page.clock.runFor(4000);
    await page.getByRole('tab', { name: (demos[1] as DemoConfig).title }).click();
    await page.getByRole('tab', { name: first.title }).click();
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
  test(`/demos/${demo.id} shows every recorded step`, async ({ page }) => {
    await page.goto(`/demos/${demo.id}`);
    await expect(page.locator('[data-step]')).toHaveCount(stepCount(demo.folder));
    await expect(page.locator('[data-demo-report]')).toBeVisible();
    await expect(page.getByRole('heading', { name: 'About this recording' })).toBeVisible();
  });
}
