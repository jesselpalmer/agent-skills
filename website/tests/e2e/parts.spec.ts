import { readFileSync } from 'node:fs';
import { expect, test } from '@playwright/test';
import { parse } from 'yaml';

/** The parts list, the reach filter, the prompt syntax switch and Fig. 1's key. */
const catalog = parse(readFileSync('src/data/skills.yaml', 'utf8')) as { skills: Record<string, { reach: string }> };
const names = Object.keys(catalog.skills);
const publishing = names.filter((name) => catalog.skills[name]?.reach === 'publishes');

test.describe('the parts list', () => {
  test('filters by reach, says how many show, and resets with Show all', async ({ page }) => {
    await page.goto('/skills');
    const rows = page.locator('.part');
    const status = page.locator('[data-parts-status]');
    await expect(rows.filter({ visible: true })).toHaveCount(names.length);
    const toggle = page.getByRole('button', { name: /^Can push and merge/ });
    await toggle.click();
    await expect(toggle).toHaveAttribute('aria-pressed', 'true');
    await expect(rows.filter({ visible: true })).toHaveCount(publishing.length);
    await expect(status).toHaveText(`Showing ${publishing.length} of ${names.length} skills.`);
    for (const name of publishing) await expect(page.locator(`#part-${name}`)).toBeVisible();
    // A job with nothing left to show loses its heading too.
    await expect(page.locator('.parts-group[data-job="decide"]')).toBeHidden();
    await page.getByRole('button', { name: 'Show all' }).click();
    await expect(toggle).toHaveAttribute('aria-pressed', 'false');
    await expect(rows.filter({ visible: true })).toHaveCount(names.length);
    await expect(page.getByRole('button', { name: 'Show all' })).toBeDisabled();
  });

  test('each row is one tab stop that opens its datasheet', async ({ page }) => {
    await page.goto('/skills');
    const row = page.locator('#part-deliver');
    await row.locator('summary').focus();
    await page.keyboard.press('Enter');
    await expect(row.locator('details')).toHaveAttribute('open', '');
    await expect(row.getByText('Can push and merge.', { exact: true })).toBeVisible();
    await expect(row.getByRole('link', { name: 'Full page for deliver' })).toBeVisible();
  });

  test('the syntax switch rewrites every example prompt and what Copy copies', async ({ page }) => {
    await page.goto('/');
    const cover = page.locator('.cover [data-agent-prompt]');
    await expect(cover).toHaveText(/^\/ci /);
    await page.getByRole('button', { name: /\$name Codex/ }).click();
    await expect(page.getByRole('button', { name: /\$name Codex/ })).toHaveAttribute('aria-pressed', 'true');
    await expect(cover).toHaveText(/^\$ci /);
    await expect(page.locator('.cover [data-command][data-kind="agent"] button')).toHaveAttribute('data-copy', /^\$ci /);
    for (const prompt of await page.locator('.part-try [data-agent-prompt]').all()) await expect(prompt).toHaveText(/^\$/);
  });

  test("Fig. 1's key rows never overlap, at any width", async ({ page }) => {
    await page.goto('/');
    for (const width of [390, 640, 1000, 1180, 1280, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      const rows = await page
        .locator('.pail-key > li')
        .evaluateAll((items) => items.map((item) => ({ top: item.getBoundingClientRect().top, bottom: item.getBoundingClientRect().bottom })));
      const gaps = rows.slice(1).map((row, i) => Math.round(row.top - (rows[i]?.bottom ?? Number.POSITIVE_INFINITY)));
      expect(gaps.every((gap) => gap >= 0), `gaps between key rows at ${width}px: ${gaps.join(', ')}`).toBe(true);
    }
  });

  test("a link to a row opens it, including from Fig. 1's key", async ({ page }) => {
    await page.goto('/skills#part-coverage');
    await expect(page.locator('#part-coverage details')).toHaveAttribute('open', '');
    await page.goto('/');
    await page.getByRole('list', { name: 'Key to Fig. 1' }).getByRole('link', { name: 'prune', exact: true }).click();
    await expect(page).toHaveURL('/#part-prune');
    await expect(page.locator('#part-prune details')).toHaveAttribute('open', '');
  });
});

test.describe('the parts list without JavaScript', () => {
  test.use({ javaScriptEnabled: false });

  test('lists every skill, and every row still opens', async ({ page }) => {
    await page.goto('/skills');
    await expect(page.locator('.part')).toHaveCount(names.length);
    await expect(page.locator('[data-parts-tools]')).toBeHidden();
    await page.locator('#part-ci summary').click();
    await expect(page.locator('#part-ci details')).toHaveAttribute('open', '');
  });
});
