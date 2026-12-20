import { describe, expect, test } from 'vitest';
import { loadDemos, reportSummary } from '../../src/lib/demos.ts';

const { demos, problems, recording } = loadDemos();

describe('recorded runs', () => {
  test('agree with demos.yaml and the recording notes', () => {
    expect(problems).toEqual([]);
  });

  test('cover CI diagnosis, coverage gaps and an independent review, in that order', () => {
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
    expect(recording.date).toMatch(/^\d{4}-\d{2}-\d{2}$/);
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

  test('do not repeat a section when the report has no opening text', () => {
    expect(reportSummary('## Cause\n\nThe cause.\n\n## More\n\nMore.\n', ['Cause'], 'r.md')).toBe('## Cause\n\nThe cause.');
  });
});
