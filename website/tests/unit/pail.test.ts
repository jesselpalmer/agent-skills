import { describe, expect, test } from 'vitest';
import { FIG_WIDTH, figLid, figTier, markShape, type FigJob, type ReachLevel } from '../../src/lib/pail.ts';
import { loadRepository } from '../../src/lib/repo/index.ts';
import { REACH_LEVELS } from '../../src/lib/reach.ts';

const repo = loadRepository();
const jobs: FigJob[] = repo.jobs.map((job) => ({
  skills: job.skills.map((skill) => ({ name: skill.name, level: REACH_LEVELS[skill.catalog.reach] })),
}));
const tiers = jobs.map((job, i) => figTier(i, jobs.length, job));

describe('Fig. 1, the pail drawn from the skills', () => {
  test('has one tier per job and one mark per skill, in order, each drawn at its reach', () => {
    expect(tiers).toHaveLength(repo.jobs.length);
    expect(tiers.flatMap((tier) => tier.marks.map((mark) => mark.name))).toEqual(repo.jobs.flatMap((job) => job.skills.map((skill) => skill.name)));
    const level = new Map(repo.skills.map((skill) => [skill.name, REACH_LEVELS[skill.catalog.reach]]));
    for (const mark of tiers.flatMap((tier) => tier.marks)) expect(mark.level, mark.name).toBe(level.get(mark.name));
  });

  test('keeps every mark inside its tier, on its center line, without touching another', () => {
    for (const [i, tier] of tiers.entries()) {
      const { top, bottom, bottomHalfWidth } = tier.bounds;
      for (const [j, mark] of tier.marks.entries()) {
        const where = `tier ${i + 1}, ${mark.name}`;
        expect(mark.y, where).toBeCloseTo((top + bottom) / 2, 5);
        // The tier is narrowest at its bottom edge, so a mark inside that width is inside the tier.
        expect(mark.x - mark.size / 2, where).toBeGreaterThan(FIG_WIDTH / 2 - bottomHalfWidth);
        expect(mark.x + mark.size / 2, where).toBeLessThan(FIG_WIDTH / 2 + bottomHalfWidth);
        const next = tier.marks[j + 1];
        if (next !== undefined) expect(next.x - mark.x, where).toBeGreaterThan(mark.size);
      }
      expect(tier.edge, `tier ${i + 1}`).toBeGreaterThan(0);
      expect(tier.edge, `tier ${i + 1}`).toBeLessThan(0.5);
    }
  });

  test('narrows each tier below the one above it, as the pail does', () => {
    const halfWidths = tiers.map((tier) => tier.bounds.topHalfWidth);
    expect(halfWidths).toEqual([...halfWidths].sort((a, b) => b - a));
    expect(new Set(halfWidths).size).toBe(halfWidths.length);
  });

  test('draws the four marks as an empty circle, a quarter, half and full', () => {
    const fills = ([0, 1, 2, 3] as ReachLevel[]).map((level) => markShape(level, 8, 8, 16));
    expect(fills.map((svg) => (svg.match(/class="mark-fill"/g) ?? []).length)).toEqual([0, 1, 1, 1]);
    for (const svg of fills) expect(svg).toMatch(/^<circle class="mark-bg"[^>]*\/>.*<circle class="mark-ring"[^>]*\/>$/);
    expect(fills[3]).toContain('<circle class="mark-fill" cx="8" cy="8" r="5.8"/>');
  });

  test("draws the lid from the brand drawing's own paths, with the grip as the only solid shape", () => {
    const lid = figLid();
    expect(lid.body).toMatch(/^<g transform="translate\(-12 0\) scale\(3\)"><path class="line" fill-rule="evenodd" d="M8 20A16 16 /);
    expect(lid.body).toContain('<rect class="grip" x="24" y="2" width="16" height="8" rx="4"/>');
    expect(lid.viewBox).toBe(`0 4 ${FIG_WIDTH} 82`);
  });

  test('stops the build when a tier holds too many skills for its marks to read', () => {
    const crowded: FigJob = { skills: Array.from({ length: 12 }, (_, i) => ({ name: `s${i}`, level: 0 as const })) };
    expect(() => figTier(0, 1, crowded)).toThrow(/tier 1 has 12 skills, too many for its marks to read/);
  });
});
