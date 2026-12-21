import { describe, expect, test } from 'vitest';
import { checkAgainst, factLines, loadDemos, numbersIn, outputLabel, plainText } from '../../src/lib/demos.ts';
import { RECORDING_FOLDER, recordedSummary, renderInline } from '../../src/lib/markdown.ts';

const { demos, problems, recording } = loadDemos();

describe('recorded runs', () => {
  test('agree with demos.yaml and the recording notes', () => {
    expect(problems).toEqual([]);
  });

  test('cover coverage gaps, an independent review and CI diagnosis, in the order the design shows them', () => {
    expect(demos.map((demo) => demo.skill)).toEqual(['coverage', 'panel', 'ci']);
  });

  test('say who ran each one', () => {
    for (const demo of demos) expect(demo.setup, demo.id).toMatch(/agent/);
  });

  test('list only steps that were recorded, in the order they ran', () => {
    for (const demo of demos) {
      const numbers = demo.picked.map(({ step }) => step.n);
      expect(numbers, demo.id).toEqual([...numbers].sort((a, b) => a - b));
      for (const { step } of demo.picked) expect(demo.steps, demo.id).toContainEqual(step);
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

describe('the label over a step\'s output', () => {
  test('says where the output came from', () => {
    const base = { n: 1, summary: 'Did a thing.', excerpt: 'out' };
    expect(outputLabel({ ...base, excerpt_source: 'Replayed after the run from the API responses; the command is unchanged.' })).toBe(
      'Replayed afterwards from files the run saved',
    );
    expect(outputLabel({ ...base, excerpt_source: 'Quoted from notes.md.' })).toBe('Quoted from notes.md.');
    expect(outputLabel({ ...base, role: 'reviewer', note: 'Full report: reviewer-1-general.md.' })).toBe('reviewer-1-general.md, saved by the run');
    expect(outputLabel({ ...base, role: 'lead', note: 'Full record: lead-notes.md.' })).toBe('lead-notes.md, saved by the run');
    expect(outputLabel({ ...base, role: 'lead', summary: 'Read the panel skill (skills/panel/SKILL.md, file tool).' })).toBe('From skills/panel/SKILL.md');
    expect(outputLabel({ ...base, role: 'lead', command: 'cat skills/panel/SKILL.md', summary: 'Read it (skills/panel/SKILL.md).' })).toBe('From the lead’s log');
    expect(outputLabel(base)).toBe('Output');
  });

  test('is one of the known kinds for every recorded excerpt', () => {
    for (const demo of demos) {
      for (const step of demo.steps.filter((s) => s.excerpt !== undefined)) {
        expect(outputLabel(step), `${demo.id} step ${step.n}`).toMatch(/^(Replayed afterwards from files the run saved|[\w.-]+\.md, saved by the run|From skills\/[\w-]+\/SKILL\.md|From the lead’s log)$/);
      }
    }
  });
});

describe('the lines of a result row', () => {
  test('include every sentence, list item, place and note, so each is checked', () => {
    expect(factLines({ label: 'Next', text: 'Nothing changed.', note: 'Ask for tests.' })).toEqual(['Nothing changed.', 'Ask for tests.']);
    expect(factLines({ label: 'Answer', paragraphs: ['One.', 'Two.'] })).toEqual(['One.', 'Two.']);
    expect(
      factLines({ label: 'Gaps', items: ['Plain.', { text: 'Gap.', where: 'install.py:21', note: 'Test it.' }, { text: 'Bare.' }], after: 'More in the report.' }),
    ).toEqual(['Plain.', 'Gap.', 'install.py:21', 'Test it.', 'Bare.', 'More in the report.']);
  });
});

describe('checking a line against its recording', () => {
  const report = '# Report\n\n**Verdict.** 82 tests pass, 6 skipped, in `install.py:337`. See [the log](log.md).\n';

  test('reads Markdown as a reader sees it', () => {
    expect(plainText(report)).toBe('# Report Verdict. 82 tests pass, 6 skipped, in install.py:337. See the log.');
  });

  test("finds whole numbers, not digits inside words or other numbers", () => {
    expect(numbersIn('PR #21 at 08:17 UTC, 15,450 homes, Python 3.9.6, commit 16f37ab, ~2 s.')).toEqual(['21', '08:17', '15,450', '3.9.6', '2']);
  });

  test("passes the report's own words, and a summary whose numbers the report gives", () => {
    expect(checkAgainst('82 tests pass, 6 skipped', report, 'r')).toEqual([]);
    expect(checkAgainst('Six skipped; 82 passed.', report, 'r')).toEqual([]);
  });

  test('names each number the report does not give', () => {
    expect(checkAgainst('83 tests pass, 6 skipped, 2 failed', report, 'r')).toEqual([
      'r: "83 tests pass, 6 skipped, 2 failed" says 83, which the recording doesn\'t.',
      'r: "83 tests pass, 6 skipped, 2 failed" says 2, which the recording doesn\'t.',
    ]);
  });

  test('reads the numbers the site writes as words, zero to twelve', () => {
    expect(numbersIn('Nine of the twelve passed; someone, none and often are not numbers. 13 is.')).toEqual(['Nine', 'twelve', '13']);
    expect(checkAgainst('Six skipped, eighty-two passed', report, 'r')).toEqual([]);
    expect(checkAgainst('Seven skipped', report, 'r')).toEqual(['r: "Seven skipped" says Seven, which the recording doesn\'t.']);
    expect(checkAgainst('6 skipped', 'Six skipped and more.', 'r')).toEqual([]);
  });

  test('does not find a number inside a longer one', () => {
    expect(checkAgainst('Ran in 69 seconds', 'Ran in 696 seconds.', 'r')).toHaveLength(1);
    expect(checkAgainst('Line 33', 'install.py:337', 'r')).toHaveLength(1);
  });
});

describe('a recorded step on the page', () => {
  /** What a reader sees of some HTML: its text, entities decoded, whitespace collapsed. */
  const seen = (html: string) =>
    html
      .replace(/<[^>]+>/g, '')
      .replace(/&#x([0-9a-f]+);/gi, (_, hex: string) => String.fromCodePoint(Number.parseInt(hex, 16)))
      .replace(/&lt;/g, '<')
      .replace(/&gt;/g, '>')
      .replace(/&quot;/g, '"')
      .replace(/&amp;/g, '&')
      .replace(/\s+/g, ' ')
      .trim();

  test('shows every summary as written, with its flattened commands as code', async () => {
    const names = new Set<string>();
    for (const demo of demos) {
      for (const step of demo.steps) {
        const html = await renderInline(recordedSummary(step.summary), `${RECORDING_FOLDER}${demo.folder}/steps.json`, names, { rawHtml: false });
        // Backticks only mark code; everything else, underscores and <redacted> included, must show.
        const expected = step.summary.replace(/~~~~sh (.+?) ~~~~/g, '$1').replace(/`/g, '').replace(/\s+/g, ' ').trim();
        expect(seen(html).replace(/`/g, ''), `${demo.id} step ${step.n}`).toBe(expected);
        expect(html, `${demo.id} step ${step.n}`).not.toContain('~~~~');
      }
    }
  });

  test('turns a flattened command into one code span, whatever it holds', () => {
    expect(recordedSummary('Ran it. ~~~~sh ls __pycache__ | grep `x` ~~~~ Done.')).toBe('Ran it. `` ls __pycache__ | grep `x` `` Done.');
  });
});
