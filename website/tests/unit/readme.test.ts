import { describe, expect, test } from 'vitest';
import {
  checkStatus,
  readmeListItem,
  readmeParagraph,
  readmeSection,
  splitAtTable,
  withoutParagraphs,
} from '../../src/lib/repo/readme.ts';
import { codeSpans, fenceTracker, findTable, parseTables, splitRow } from '../../src/lib/repo/tables.ts';
import { parseScenarios } from '../../src/lib/repo/scenarios.ts';

const readme = `# Title

Intro paragraph.

## Install

First paragraph.

\`\`\`sh
git clone https://example.com/x.git
\`\`\`

### Sub

- **Linked to this checkout.** Pull and rerun.
- **Other.** Something else.

## Compatibility

Before the table.

| Agent | Checked |
| --- | --- |
| A | yes |

After the table.
`;

describe('README sections', () => {
  test('a section runs to the next heading of the same level', () => {
    const section = readmeSection(readme, 'Install');
    expect(section).toContain('### Sub');
    expect(section).not.toContain('## Compatibility');
  });

  test('without subsections, a section stops at its first subheading', () => {
    const section = readmeSection(readme, 'Install', { subsections: false });
    expect(section).toContain('git clone');
    expect(section).not.toContain('Sub');
  });

  test('a missing section stops the build with the heading it needs', () => {
    expect(() => readmeSection(readme, 'Uninstall')).toThrow(/Uninstall/);
  });

  test('a heading inside a code block is not a heading', () => {
    const text = '## A\n\n```md\n## B\n```\n\nstill A\n\n## C\n';
    expect(readmeSection(text, 'A')).toContain('still A');
  });

  test('a ``` line inside a ~~~ block does not end the block', () => {
    const text = '## A\n\n~~~md\n```\n## B\n~~~\n\nstill A\n\n## C\n';
    expect(readmeSection(text, 'A')).toContain('still A');
  });

  test('a section with no text of its own stops the build', () => {
    expect(() => readmeSection('## A\n### B\n\nText.\n', 'A', { subsections: false })).toThrow(/no text of its own/);
  });

  test('a quoted paragraph must exist exactly once', () => {
    expect(readmeParagraph(readme, 'First paragraph')).toBe('First paragraph.');
    expect(() => readmeParagraph(readme, 'Missing words')).toThrow(/0 paragraphs/);
  });

  test('a section can leave out paragraphs the page shows elsewhere, each there exactly once', () => {
    const section = readmeSection(readme, 'Install', { subsections: false });
    expect(withoutParagraphs(section, ['First paragraph'])).toBe('```sh\ngit clone https://example.com/x.git\n```');
    expect(() => withoutParagraphs(section, ['Reworded paragraph'])).toThrow(/0 paragraphs starting "Reworded paragraph"/);
  });

  test('a list item is found by its bold lead', () => {
    expect(readmeListItem(readmeSection(readme, 'Sub'), 'Linked to this checkout.')).toBe(
      '**Linked to this checkout.** Pull and rerun.',
    );
    expect(() => readmeListItem(readmeSection(readme, 'Sub'), 'Nope.')).toThrow();
  });

  test("a list item keeps its own continuation lines but not the paragraph after the list", () => {
    const section = '- **First.** One.\n- **Last.** Two,\n  continued.\n\nA paragraph after the list.\n';
    expect(readmeListItem(section, 'Last.')).toBe('**Last.** Two,\n  continued.');
  });

  test('a section splits around its table', () => {
    const { before, after } = splitAtTable(readmeSection(readme, 'Compatibility'));
    expect(before).toBe('Before the table.');
    expect(after).toBe('After the table.');
  });
});

describe('Markdown tables', () => {
  test('cells keep pipes inside code spans and escaped pipes', () => {
    expect(splitRow('| `a | b` | c \\| d | e |')).toEqual(['`a | b`', 'c | d', 'e']);
  });

  test('a table is found by its header, and only one may match', () => {
    const tables = parseTables(readme);
    expect(findTable(tables, ['Agent', 'Checked'], 'README.md').rows).toEqual([['A', 'yes']]);
    expect(() => findTable(tables, ['Nope'], 'README.md')).toThrow();
  });

  test('code spans come out of a cell', () => {
    expect(codeSpans('Run `prune` then `wrap`.')).toEqual(['prune', 'wrap']);
  });
});

describe('compatibility status', () => {
  test('verified needs the skills to appear and a read-only run that names the skill', () => {
    expect(checkStatus('All 17', '`prune`')).toBe('verified');
  });
  test('partly checked when only the skills appeared', () => {
    expect(checkStatus('All 17', 'Not checked (needs a paid API key)')).toBe('partial');
    expect(checkStatus('All 17', 'Not completed in headless mode (`agy -p`)')).toBe('partial');
  });
  test('not yet checked when the row says so', () => {
    expect(checkStatus('Not yet checked', 'Not yet checked')).toBe('unchecked');
  });
  test('any other wording stops the build instead of being guessed at', () => {
    expect(() => checkStatus('17 of 17', '`prune`')).toThrow(/All <number>/);
  });
});

describe('fenced code blocks', () => {
  test('close only with the same character, at least as many of them', () => {
    const fenced = fenceTracker();
    const lines = ['text', '````md', '```', 'inside', '````', 'after'];
    expect(lines.map((line) => fenced(line))).toEqual([false, true, true, true, true, false]);
  });
  test('a line of inline code is not a fence', () => {
    expect(fenceTracker()('```a` b```')).toBe(false);
  });
});

describe('written test cases', () => {
  test('any two-column table with an Expected behavior column counts', () => {
    const markdown = '| Request and setup | Expected behavior |\n| --- | --- |\n| `ci` on a PR. | Find the cause. |\n';
    expect(parseScenarios(markdown, 'tests/ci.md')).toEqual({
      scenarios: [{ prompt: '`ci` on a PR.', expected: 'Find the cause.', file: 'tests/ci.md', section: '' }],
      problems: [],
    });
  });

  test('a table that looks like test cases but cannot be read is a problem, not a silent skip', () => {
    const markdown = '| Prompt | Expected behavior | Notes |\n| --- | --- | --- |\n| a | b | c |\n';
    expect(parseScenarios(markdown, 'tests/x.md').problems).toEqual([
      'tests/x.md:1: a test case table needs two columns, the second named "Expected behavior".',
    ]);
  });

  test('a row with an unescaped pipe is a problem', () => {
    const markdown = '# Cases\n\n| Prompt | Expected behavior |\n| --- | --- |\n| a | b |\n| a | b | c |\n';
    const { scenarios, problems } = parseScenarios(markdown, 'tests/x.md');
    expect(scenarios).toHaveLength(1);
    expect(problems).toEqual(['tests/x.md:6: this row has 3 cells, not 2. Write a | inside a cell as \\|.']);
  });
});
