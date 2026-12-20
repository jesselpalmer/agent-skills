import { readFileSync } from 'node:fs';
import { expect, test, type Page } from '@playwright/test';
import { parse } from 'yaml';

/** The stopping-point selector on the band: a native radio group that CSS alone drives. */
type Point = { id: string; label: string; stages: number };
const data = parse(readFileSync('src/data/skills.yaml', 'utf8')) as { stoppingPoints: Point[]; stages: string[] };
const points = data.stoppingPoints;
const full = points.at(-1) as Point;
const local = points.find((point) => point.id === 'local-only') as Point;
const radio = (page: Page, point: Point) => page.locator('.selector').getByRole('radio', { name: point.label });

async function expectShown(page: Page, shown: Point) {
  await expect(radio(page, shown)).toBeChecked();
  for (const point of points) {
    const panel = page.locator(`.pos[data-pos="${point.id}"]`);
    if (point.id === shown.id) await expect(panel).toBeVisible();
    else await expect(panel).toBeHidden();
  }
  const panel = page.locator(`.pos[data-pos="${shown.id}"]`);
  await expect(panel.locator('.stages li.yes')).toHaveCount(shown.stages);
  await expect(panel.locator('.stages li.no')).toHaveCount(data.stages.length - shown.stages);
}

for (const javaScriptEnabled of [true, false]) {
  test.describe(`the stopping-point selector, JavaScript ${javaScriptEnabled ? 'on' : 'off'}`, () => {
    test.use({ javaScriptEnabled });

    test('starts at a full run, which is what a run with no limits added does, and shows one position at a time', async ({ page }) => {
      await page.goto('/');
      await expect(page.locator('.stop').filter({ has: page.getByRole('radio', { name: full.label }) })).toContainText('Default');
      await expectShown(page, full);
      await radio(page, local).check();
      await expectShown(page, local);
    });
  });
}

test('the arrow keys move between positions', async ({ page }) => {
  await page.goto('/');
  await radio(page, full).focus();
  await page.keyboard.press('ArrowLeft');
  await expectShown(page, points.at(-2) as Point);
});

test('only an example that stops before a merge can be copied', async ({ page }) => {
  await page.goto('/');
  await expect(page.locator(`.pos[data-pos="${full.id}"] .prompt-line`)).toHaveCount(1);
  await expect(page.locator(`.pos[data-pos="${full.id}"] button.copy`)).toHaveCount(0);
  for (const point of points.filter((p) => p.stages < full.stages)) {
    await expect(page.locator(`.pos[data-pos="${point.id}"] .prompt-line button.copy`), point.id).toHaveCount(1);
  }
});
