import { readFileSync } from 'node:fs';
import { expect, test, type Page } from '@playwright/test';
import { parse } from 'yaml';

/** The stopping-point selector on the oxide band: a native radio group that CSS alone drives. */
type Point = { id: string; label: string; stages: number };
const data = parse(readFileSync('src/data/skills.yaml', 'utf8')) as { stoppingPoints: Point[]; stages: string[] };
const points = data.stoppingPoints;
const full = points.at(-1) as Point;
const local = points.find((point) => point.id === 'local-only') as Point;

async function expectShown(page: Page, shown: Point) {
  for (const point of points) {
    const panel = page.locator(`.stop-panel[data-stop="${point.id}"]`);
    if (point.id === shown.id) await expect(panel).toBeVisible();
    else await expect(panel).toBeHidden();
  }
  const panel = page.locator(`.stop-panel[data-stop="${shown.id}"]`);
  await expect(panel.locator('.stages .does')).toHaveCount(shown.stages);
  await expect(panel.locator('.stages .not')).toHaveCount(data.stages.length - shown.stages);
}

for (const javaScriptEnabled of [true, false]) {
  test.describe(`the stopping-point selector, JavaScript ${javaScriptEnabled ? 'on' : 'off'}`, () => {
    test.use({ javaScriptEnabled });

    test('starts at the full run, which is what a bare run does, and shows one position at a time', async ({ page }) => {
      await page.goto('/');
      await expect(page.getByRole('radio', { name: full.label })).toBeChecked();
      await expectShown(page, full);
      await page.getByRole('radio', { name: local.label }).check();
      await expectShown(page, local);
    });
  });
}

test('the arrow keys move between positions', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('radio', { name: full.label }).focus();
  await page.keyboard.press('ArrowLeft');
  const previous = points.at(-2) as Point;
  await expect(page.getByRole('radio', { name: previous.label })).toBeChecked();
  await expectShown(page, previous);
});
