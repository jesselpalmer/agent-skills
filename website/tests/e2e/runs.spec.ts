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
// Each run is introduced by the reader's question it answers, as the design asks.
const tab = (page: Page, demo: Entry) => page.getByRole('tab', { name: `${demo.skill} ${demo.question}` });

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
      await expect(run.locator('.result-head')).toHaveText(demo.result.headline);
      await expect(run.locator(`#run-${demo.id}-prompt`)).toHaveText(demo.prompt);
      await expect(run.locator('.steps > li')).toHaveCount(demo.steps.length);
      await expect(run.getByRole('link', { name: `Full log of the ${demo.skill} run, ${stepCount(demo.folder)} steps` })).toHaveAttribute('href', `/runs/${demo.id}`);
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
    // Tab leaves the tab list for the selected run's first control.
    await page.keyboard.press('Tab');
    await expect(page.locator(`#run-${first.id}`).locator(':focus')).toHaveCount(1);
  });

  test('a step opens to show what it ran, labeled with where any output came from', async ({ page }) => {
    await page.goto('/');
    const run = page.locator(`#run-${last.id}`);
    await tab(page, last).click();
    const step = run.locator('.steps > li').filter({ has: page.locator('.step-out') }).first();
    await expect(step.locator('.step-body')).toBeHidden();
    await step.locator('summary').click();
    await expect(step.locator('.step-body')).toBeVisible();
    await expect(step.locator('.step-cmd')).toBeVisible();
    await expect(step.locator('.step-out > .label')).toHaveText(/\S/);
    await expect(step.locator('.step-out pre')).toBeVisible();
  });

  test("each step's output on the home page shows something, and no more than 12 lines of it", async ({ page }) => {
    await page.goto('/');
    await page.evaluate(() => document.querySelectorAll('details').forEach((details) => (details.open = true)));
    const outputs = await page.locator('.step-out pre').evaluateAll((pres) => pres.map((pre) => (pre.textContent ?? '').split('\n').filter((line) => line.trim() !== '' && line.trim() !== '…')));
    expect(outputs.length).toBeGreaterThan(0);
    for (const lines of outputs) {
      expect(lines.length).toBeGreaterThan(0);
      expect(lines.length).toBeLessThanOrEqual(12);
    }
  });

  test('a long output on the home page shows the lines its run picked, with … wherever lines are left out', async ({ page }) => {
    await page.goto('/');
    let checked = 0;
    let ciTwelve: string[] | undefined;
    for (const demo of demos) {
      const recorded = JSON.parse(readFileSync(`src/data/demos/${demo.folder}/steps.json`, 'utf8')) as { n: number; excerpt?: string }[];
      await tab(page, demo).click();
      for (const [at, picked] of demo.steps.entries()) {
        if (picked.lines === undefined) continue;
        const output = (recorded.find((step) => step.n === picked.n)?.excerpt ?? '').replace(/\n$/, '').split('\n');
        const expected: string[] = [];
        let last = 0;
        for (const [from, to] of picked.lines) {
          if (from > last + 1) expected.push('…');
          expected.push(...output.slice(from - 1, to));
          last = to;
        }
        if (last < output.length) expected.push('…');
        const step = page.locator(`#run-${demo.id} .steps > li`).nth(at);
        await step.locator('summary').click();
        const shown = ((await step.locator('.step-out pre').textContent()) ?? '').split('\n');
        expect(shown, `${demo.id} step ${picked.n}`).toEqual(expected);
        if (demo.id === 'ci' && picked.n === 12) ciTwelve = shown;
        checked++;
      }
    }
    expect(checked).toBeGreaterThan(0);
    // One case written out, so the test does not only repeat the rule above: the ci run cuts step
    // 12's 35 lines of log to lines 30 to 35.
    expect(ciTwelve).toHaveLength(7);
    expect(ciTwelve?.[0]).toBe('…');
    expect(ciTwelve?.[1]).toBe('383:2026-12-20T07:45:29.3308070Z FAIL: test_unknown_agent_writes_nothing (test_install.InstallerTests)');
    expect(ciTwelve?.at(-1)).toBe('395:2026-12-20T07:45:29.3348750Z ##[error]Process completed with exit code 1.');
  });

  test('a link into a run that is not selected selects it', async ({ page }) => {
    await page.goto(`/#run-${last.id}-result`);
    await expectSelected(page, last);
  });
});

test.describe('recorded runs without JavaScript', () => {
  test.use({ javaScriptEnabled: false });

  test('every run on the home page is shown, under its own heading, with its result', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByRole('tablist')).toBeHidden();
    for (const demo of demos) {
      const run = page.locator(`#run-${demo.id}`);
      await expect(run.getByRole('heading', { name: `${demo.skill} ${demo.question}` })).toBeVisible();
      await expect(run.locator('.result-head')).toHaveText(demo.result.headline);
      await expect(run.locator('.steps > li')).toHaveCount(demo.steps.length);
    }
  });
});

for (const demo of demos) {
  test(`/runs/${demo.id} shows the result, every recorded step and every caveat`, async ({ page }) => {
    await page.goto(`/runs/${demo.id}`);
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(demo.question);
    await expect(page).toHaveTitle(new RegExp(`^${demo.question.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')} A recorded run of ${demo.skill}, `));
    await expect(page.locator('#run-prompt')).toHaveText(demo.prompt);
    await expect(page.locator('.result-head')).toHaveText(demo.result.headline);
    await expect(page.locator('.rp-log > li')).toHaveCount(stepCount(demo.folder));
    await expect(page.locator('#record').getByRole('heading', { level: 2 })).toHaveText(/^The reports?, as (the agent wrote it|they were written)$/);
    const caveats = page.locator('#caveats');
    for (const caveat of demo.caveats) {
      await expect(caveats.getByRole('heading', { name: caveat.title })).toBeVisible();
      // The caveat is Markdown; compare its words without code-span backticks.
      await expect(caveats).toContainText(caveat.text.replaceAll('`', ''));
    }
  });
}
