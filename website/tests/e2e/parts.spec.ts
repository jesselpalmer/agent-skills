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

  test('shows the skills of every reach that is pressed, and hides them again when it is released', async ({ page }) => {
    await page.goto('/skills');
    const rows = page.locator('.part');
    const reading = names.filter((name) => catalog.skills[name]?.reach === 'reads');
    const readsOnly = page.getByRole('button', { name: /^Reads only/ });
    const pushes = page.getByRole('button', { name: /^Can push and merge/ });
    await readsOnly.click();
    await pushes.click();
    await expect(rows.filter({ visible: true })).toHaveCount(reading.length + publishing.length);
    await expect(page.locator('[data-parts-status]')).toHaveText(`Showing ${reading.length + publishing.length} of ${names.length} skills.`);
    await readsOnly.click();
    await expect(readsOnly).toHaveAttribute('aria-pressed', 'false');
    await expect(rows.filter({ visible: true })).toHaveCount(publishing.length);
    await pushes.click();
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

  test("the syntax switch rewrites the list's example prompts and what Copy copies, and nothing else", async ({ page }) => {
    await page.goto('/');
    await page.getByRole('button', { name: /\$name Codex/ }).click();
    await expect(page.getByRole('button', { name: /\$name Codex/ })).toHaveAttribute('aria-pressed', 'true');
    const prompts = await page.locator('[data-parts] [data-agent-prompt]').all();
    expect(prompts.length).toBeGreaterThan(17);
    for (const prompt of prompts) await expect(prompt).toHaveText(/^\$[a-z]/);
    const sheet = page.locator('#part-ci [data-command][data-kind="agent"]');
    await expect(sheet.locator('button')).toHaveAttribute('data-copy', /^\$ci /);
    // Only the prefix changes: the prompt keeps the pieces it wraps between.
    await expect(sheet.locator('.nw').first()).toHaveText('$ci');
    // The cover shows both forms already, and the band's examples stay as written.
    await expect(page.locator('.cover [data-agent-prompt]')).toHaveText(/^\/ci /);
    await expect(page.locator('.cover [data-command][data-kind="agent"] button')).toHaveAttribute('data-copy', /^\/ci /);
    for (const prompt of await page.locator('.stops [data-agent-prompt]').all()) await expect(prompt).toHaveText(/^\//);
  });

  test('a link to a row that a filter hides clears the filter and opens the row', async ({ page }) => {
    await page.goto('/skills');
    await page.getByRole('button', { name: /Reads only/ }).click();
    await expect(page.locator('#part-deliver')).toBeHidden();
    await page.getByRole('list', { name: 'Key to Fig. 1' }).getByRole('link', { name: 'deliver', exact: true }).click();
    await expect(page.locator('#part-deliver')).toBeVisible();
    await expect(page.locator('#part-deliver details')).toHaveAttribute('open', '');
    await expect(page.locator('[data-parts-status]')).toHaveText(/^Showing all \d+ skills\.$/);
    await expect(page.getByRole('button', { name: 'Show all' })).toBeDisabled();
  });

  test("Fig. 1's key entries never overlap, at any width", async ({ page }) => {
    await page.goto('/');
    for (const width of [320, 390, 640, 1000, 1180, 1280, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      const overlaps = await page.locator('.pail-key > li').evaluateAll((items) => {
        const boxes = items.map((item) => item.getBoundingClientRect());
        const found: string[] = [];
        boxes.forEach((a, i) =>
          boxes.slice(i + 1).forEach((b, j) => {
            const apart = a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top;
            if (!apart) found.push(`${i + 1} and ${i + j + 2}`);
          }),
        );
        return found;
      });
      expect(overlaps, `key entries that overlap at ${width}px`).toEqual([]);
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
