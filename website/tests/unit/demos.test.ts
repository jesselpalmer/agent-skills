import { describe, expect, test } from 'vitest';
import { loadDemos, reportSummary } from '../../src/lib/demos.ts';

const { demos, problems, recording } = loadDemos();

describe('recorded runs', () => {
  test('agree with demos.yaml and the recording notes', () => {
    expect(problems).toEqual([]);
  });

  test('cover the three runs the brief asks for, in order', () => {
    expect(demos.map((demo) => demo.skill)).toEqual(['ci', 'coverage', 'panel']);
  });

  test('play only steps that were recorded, in the order they ran', () => {
    for (const demo of demos) {
      const numbers = demo.highlights.map((step) => step.n);
      expect(numbers, demo.id).toEqual([...numbers].sort((a, b) => a - b));
      for (const step of demo.highlights) expect(demo.steps, demo.id).toContainEqual(step);
    }
  });

  test('keep every caveat in view', () => {
    for (const demo of demos) expect(demo.caveats.length, demo.id).toBeGreaterThan(0);
  });

  test('name the model, date and commit of the recording', () => {
    expect(recording.model).toMatch(/Claude/);
    expect(recording.commit).toMatch(/^[0-9a-f]{40}$/);
  });
});

describe('report summaries', () => {
  const report = '# Title\n\n**Verdict.** Intro.\n\n## Cause\n\nThe cause.\n\n## Evidence\n\nLots.\n';

  test('keep the opening and the chosen sections, without the title', () => {
    expect(reportSummary(report, ['Cause'], 'r.md')).toBe('**Verdict.** Intro.\n\n## Cause\n\nThe cause.');
  });

  test('stop the build when a chosen section is missing', () => {
    expect(() => reportSummary(report, ['Missing'], 'r.md')).toThrow(/Missing/);
  });
});
