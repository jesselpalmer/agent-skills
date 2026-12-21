import { readFileSync } from 'node:fs';
import { expect, test, type Page } from '@playwright/test';
import { parse } from 'yaml';

/** The parts list, its reach filter, the agent choice for example prompts, and Fig. 1's key. */
const catalog = parse(readFileSync('src/data/skills.yaml', 'utf8')) as { skills: Record<string, { reach: string }> };
const names = Object.keys(catalog.skills);
const withReach = (reach: string) => names.filter((name) => catalog.skills[name]?.reach === reach);
const publishing = withReach('publishes');
const reach = (page: Page, value: string) => page.locator(`.reach-filter input[value="${value}"]`);
const rows = (page: Page) => page.locator('.parts-wrap .row');

test.describe('the parts list', () => {
  test('filters by reach, keeps the count true and says what changed', async ({ page }) => {
    await page.goto('/skills');
    await expect(rows(page).filter({ visible: true })).toHaveCount(names.length);
    await expect(page.locator('.parts-n')).toHaveText(String(names.length));
    await reach(page, 'publishes').check();
    await expect(rows(page).filter({ visible: true })).toHaveCount(publishing.length);
    for (const name of publishing) await expect(page.locator(`#part-${name}`)).toBeVisible();
    await expect(page.locator('.parts-n')).toHaveText(String(publishing.length));
    await expect(page.locator('#site-live')).toHaveText(`Showing ${publishing.length} of ${names.length} skills.`);
    // A job with nothing left to show loses its heading too.
    await expect(page.locator('#job-decide')).toBeHidden();
    // Only the chosen mark's definition shows.
    await expect(page.locator('.rf-def[data-for="publishes"]')).toBeVisible();
    await expect(page.locator('.rf-def[data-for="reads"]')).toBeHidden();
    await reach(page, 'all').check();
    await expect(rows(page).filter({ visible: true })).toHaveCount(names.length);
    await expect(page.locator('.parts-n')).toHaveText(String(names.length));
  });

  test('each row is one tab stop that opens its sheet', async ({ page }) => {
    await page.goto('/skills');
    const row = page.locator('#part-deliver');
    await row.locator('summary').focus();
    await page.keyboard.press('Enter');
    await expect(row).toHaveAttribute('open', '');
    await expect(row.getByRole('link', { name: /^Full page for deliver/ })).toBeVisible();
    await expect(row.getByRole('button', { name: 'Copy the install command for deliver' })).toBeVisible();
    await page.keyboard.press('Tab');
    await expect(row.getByRole('link', { name: /^Full page for deliver/ })).toBeFocused();
  });

  test('a link to a job that the filter hides clears the filter and shows it', async ({ page }) => {
    await page.goto('/skills');
    await reach(page, 'publishes').check();
    await expect(page.locator('#job-decide')).toBeHidden();
    await page.locator('.fig1-key a[href="#job-decide"]').click();
    await expect(page.locator('#job-decide')).toBeVisible();
    await expect(page.locator('#job-decide')).toBeInViewport();
    await expect(reach(page, 'all')).toBeChecked();
    await expect(page.locator('.parts-n')).toHaveText(String(names.length));
  });

  test('a link to a row opens it', async ({ page }) => {
    await page.goto('/skills#part-coverage');
    await expect(page.locator('#part-coverage')).toHaveAttribute('open', '');
    await expect(page.locator('#part-coverage')).toBeInViewport();
  });

  test("Fig. 1's key entries and legend never overlap, at any width", async ({ page }) => {
    await page.goto('/');
    for (const width of [320, 390, 640, 1000, 1180, 1280, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      const overlaps = await page.locator('.fig1-key, .fig1-legend > li').evaluateAll((items) => {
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
});

test.describe('the agent choice for example prompts', () => {
  test('rewrites every example prompt and what Copy copies, on every page, and is remembered', async ({ page, context, browserName }) => {
    test.skip(browserName !== 'chromium', 'Clipboard permissions are Chromium-only in Playwright.');
    await context.grantPermissions(['clipboard-read', 'clipboard-write']);
    await page.goto('/');
    await page.locator('.proc .syn-in[value="dollar"]').check();
    await expect(page.locator('#site-live')).toHaveText('Example prompts now start with a dollar sign, for Codex.');
    await expect(page.locator('#cover-first')).toHaveText(/^\$prune\b/, { useInnerText: true });
    await page.getByRole('button', { name: 'Copy step 3, the first prompt' }).click();
    expect(await page.evaluate(() => navigator.clipboard.readText())).toMatch(/^\$prune\b/);
    // Every prompt that is not a record of what was typed follows the choice.
    await expect(page.locator('.prompt .syn-slash').filter({ visible: true })).toHaveCount(0);
    // The choice holds on the next page, where it has no switch, and after a reload.
    await page.goto('/skills');
    await page.locator('#part-ci summary').click();
    const prompt = page.locator('#part-ci .prompt-line').first();
    await expect(prompt.locator('.prompt')).toHaveText(/^\$ci\b/, { useInnerText: true });
    await prompt.getByRole('button').click();
    expect(await page.evaluate(() => navigator.clipboard.readText())).toMatch(/^\$ci\b/);
    await page.goto('/skills/ci');
    await expect(page.locator('.syn-in[value="dollar"]')).toBeChecked();
    await page.reload();
    await expect(page.locator('.prompt .syn-dollar').first()).toBeVisible();
    // A record of what was typed stays as it was typed.
    await page.goto('/runs/ci');
    await expect(page.locator('#run-prompt')).toHaveText(/^\/ci\b/);
  });
});

test.describe('the parts list without JavaScript', () => {
  test.use({ javaScriptEnabled: false });

  test('lists every skill, still filters, and every row opens', async ({ page }) => {
    await page.goto('/skills');
    await expect(rows(page)).toHaveCount(names.length);
    await expect(page.locator('.parts-count')).toBeHidden();
    await reach(page, 'publishes').check();
    await expect(rows(page).filter({ visible: true })).toHaveCount(publishing.length);
    await reach(page, 'all').check();
    await page.locator('#part-ci summary').click();
    await expect(page.locator('#part-ci')).toHaveAttribute('open', '');
  });

  test('the agent choice switches the prompts on its page', async ({ page }) => {
    await page.goto('/');
    await page.locator('.proc .syn-in[value="name"]').check();
    await expect(page.locator('#cover-first')).toHaveText(/^Use the prune skill: /, { useInnerText: true });
    await expect(page.locator('.prompt .syn-slash').filter({ visible: true })).toHaveCount(0);
  });
});
