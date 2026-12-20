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
const tab = (page: Page, demo: Entry) => page.getByRole('tab', { name: demo.question });

/** Every tab says whether it is selected, only the selected one is in the Tab order, and only its run shows. */
async function expectSelected(page: Page, selected: Entry) {
  for (const demo of demos) {
    const isSelected = demo.id === selected.id;
    await expect(tab(page, demo)).toHaveAttribute('aria-selected', String(isSelected));
    await expect(tab(page, demo)).toHaveAttribute('tabindex', isSelected ? '0' : '-1');
    if (isSelected) await expect(page.locator(`#run-${demo.id}`)).toBeVisible();
    else await expect(page.locator(`#run-${demo.id}`)).toBeHidden();
  }
}

test.describe('recorded runs on the home page', () => {
  test('show their result at once, with no playing or waiting', async ({ page }) => {
    await page.goto('/');
    for (const demo of demos) {
      await tab(page, demo).click();
      const run = page.locator(`#run-${demo.id}`);
      await expect(run.locator('.run-headline')).toHaveText(demo.result.headline);
      await expect(run.locator('.run-prompt')).toHaveText(demo.prompt);
      await expect(run.locator('.steps > li')).toHaveCount(demo.steps.length);
      await expect(run.getByRole('link', { name: `Full log, ${stepCount(demo.folder)} steps` })).toHaveAttribute('href', `/runs/${demo.id}`);
    }
  });

  test('tabs switch runs with the mouse', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByRole('tablist', { name: 'Recorded runs' }).getByRole('tab')).toHaveCount(demos.length);
    await expect(page.getByRole('tabpanel')).toHaveCount(1);
    await expectSelected(page, first);
    await tab(page, second).click();
    await expectSelected(page, second);
  });

  test('tabs follow the arrow keys, wrapping at both ends, and Home and End', async ({ page }) => {
    await page.goto('/');
    await tab(page, first).focus();
    await page.keyboard.press('ArrowLeft');
    await expect(tab(page, last)).toBeFocused();
    await expectSelected(page, last);
    await page.keyboard.press('ArrowRight');
    await expect(tab(page, first)).toBeFocused();
    await expectSelected(page, first);
    await page.keyboard.press('End');
    await expectSelected(page, last);
    await page.keyboard.press('Home');
    await expectSelected(page, first);
    // Tab leaves the tab list for the selected run.
    await page.keyboard.press('Tab');
    await expect(page.locator(`#run-${first.id}`)).toBeFocused();
  });

  test('a step opens to show the command it ran', async ({ page }) => {
    await page.goto('/');
    const step = page.locator(`#run-${first.id} .steps > li`).first();
    await expect(step.getByText('Command', { exact: true })).toBeHidden();
    await step.locator('summary').click();
    await expect(step.locator('.output').first()).toBeVisible();
  });
});

test.describe('recorded runs without JavaScript', () => {
  test.use({ javaScriptEnabled: false });

  test('every run on the home page is shown, under its own heading, with its result', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByRole('tablist')).toBeHidden();
    for (const demo of demos) {
      const run = page.locator(`#run-${demo.id}`);
      await expect(run.getByRole('heading', { name: demo.question })).toBeVisible();
      await expect(run.locator('.run-headline')).toHaveText(demo.result.headline);
      await expect(run.locator('.steps > li')).toHaveCount(demo.steps.length);
    }
  });
});

for (const demo of demos) {
  test(`/runs/${demo.id} shows the result, every recorded step and every caveat`, async ({ page }) => {
    await page.goto(`/runs/${demo.id}`);
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(demo.question);
    await expect(page.locator('.run-headline')).toHaveText(demo.result.headline);
    await expect(page.locator('.log > li')).toHaveCount(stepCount(demo.folder));
    await expect(page.getByRole('heading', { name: 'The report, as the agent wrote it' })).toBeVisible();
    const about = page.locator('section', { has: page.getByRole('heading', { name: 'About this recording' }) });
    for (const caveat of demo.caveats) {
      // The caveat is Markdown; compare its words without code-span backticks.
      await expect(about).toContainText(caveat.text.replaceAll('`', ''));
    }
  });
}
