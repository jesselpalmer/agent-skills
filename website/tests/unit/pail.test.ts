import { describe, expect, test } from 'vitest';
import { pailDrawing, type PailJob } from '../../src/lib/pail.ts';
import { loadRepository } from '../../src/lib/repo/index.ts';

const repo = loadRepository();
const jobs: PailJob[] = repo.jobs.map((job) => ({ number: job.number, skills: job.skills }));
const drawing = pailDrawing(jobs);

/** The y of a tier's top edge, read back from its outline. */
const tierTop = (path: string) => Number(/^M[\d.]+ ([\d.]+)/.exec(path)?.[1]);

describe('Fig. 1, the pail drawn from the skills', () => {
  test('has one tier per job and one bar per skill, in order', () => {
    expect(drawing.tiers.map((tier) => tier.number)).toEqual(repo.jobs.map((job) => job.number));
    expect(drawing.tiers.flatMap((tier) => tier.bars.map((bar) => bar.skill))).toEqual(
      repo.jobs.flatMap((job) => job.skills.map((skill) => skill.name)),
    );
  });

  test('draws each bar to the length of its SKILL.md', () => {
    const bars = drawing.tiers.flatMap((tier) => tier.bars);
    const words = new Map(repo.skills.map((skill) => [skill.name, skill.words]));
    const longest = Math.max(...bars.map((bar) => bar.height));
    for (const bar of bars) {
      const expected = Math.max(3, (longest * (words.get(bar.skill) ?? 0)) / Math.max(...words.values()));
      expect(bar.height, bar.skill).toBeCloseTo(expected, 1);
    }
  });

  test('keeps every bar inside its tier, standing on the same floor', () => {
    for (const tier of drawing.tiers) {
      const top = tierTop(tier.path);
      const floors = new Set(tier.bars.map((bar) => Math.round(bar.y + bar.height)));
      expect(floors.size, `tier ${tier.number}`).toBe(1);
      for (const bar of tier.bars) {
        expect(bar.y, bar.skill).toBeGreaterThan(tier.rim.y + tier.rim.height);
        expect(bar.x, bar.skill).toBeGreaterThan(tier.rim.x);
        expect(bar.x + bar.width, bar.skill).toBeLessThan(tier.rim.x + tier.rim.width);
      }
      expect(top).toBeGreaterThan(0);
    }
  });

  test('places the key rows top to bottom inside the drawing, and the pail inside its frame', () => {
    const middles = drawing.tiers.map((tier) => tier.middle);
    expect(middles).toEqual([...middles].sort((a, b) => a - b));
    expect(Math.min(...middles)).toBeGreaterThan(0);
    expect(Math.max(...middles)).toBeLessThan(100);
    const last = drawing.tiers.at(-1);
    expect(last && tierTop(last.path) + 96).toBeLessThanOrEqual(drawing.height);
    for (const tier of drawing.tiers) expect(tier.balloon.cx + tier.balloon.r).toBeLessThanOrEqual(drawing.width);
  });

  test('assembles with the first tier under the lid and each tier sitting on the one above', () => {
    const assembled = drawing.tiers.map((tier) => tierTop(tier.path) + tier.stacked);
    expect(assembled[0]).toBe(drawing.lidRim.y + drawing.lidRim.height);
    expect(assembled.slice(1).map((top, i) => top - (assembled[i] ?? 0))).toEqual(assembled.slice(1).map(() => 96));
    for (const tier of drawing.tiers) expect(tier.stacked).toBeLessThanOrEqual(0);
  });

  test('grows with the skills: a new job adds a tier, a new skill a bar', () => {
    const more = pailDrawing([...jobs, { number: jobs.length + 1, skills: [{ name: 'new', words: 900 }] }]);
    expect(more.tiers).toHaveLength(jobs.length + 1);
    expect(more.height).toBeGreaterThan(drawing.height);
    expect(more.tiers.at(-1)?.bars.map((bar) => bar.skill)).toEqual(['new']);
  });

  test('narrows every bar when a tier gets crowded, keeping the bars inside the tier', () => {
    const crowded = Array.from({ length: 8 }, (_, i) => ({ name: `skill-${i}`, words: 500 }));
    const narrow = pailDrawing([...jobs.slice(0, -1), { number: jobs.length, skills: crowded }]);
    const widths = new Set(narrow.tiers.flatMap((tier) => tier.bars.map((bar) => bar.width)));
    expect(widths.size).toBe(1);
    expect([...widths][0]).toBeLessThan(drawing.tiers[0]?.bars[0]?.width ?? 0);
    const last = narrow.tiers.at(-1);
    for (const bar of last?.bars ?? []) {
      expect(bar.x).toBeGreaterThan(last?.rim.x ?? Infinity);
      expect(bar.x + bar.width).toBeLessThan((last?.rim.x ?? 0) + (last?.rim.width ?? 0));
    }
  });

  test('refuses a tier too crowded to draw, rather than drawing slivers', () => {
    const crowded = Array.from({ length: 11 }, (_, i) => ({ name: `skill-${i}`, words: 500 }));
    expect(() => pailDrawing([...jobs.slice(0, -1), { number: jobs.length, skills: crowded }])).toThrow(
      `Fig. 1: tier ${jobs.length} has 11 skills, too many to draw. Widen the tiers in src/lib/pail.ts.`,
    );
  });
});
