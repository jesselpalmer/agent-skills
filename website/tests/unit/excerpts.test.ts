import { describe, expect, test } from 'vitest';
import { carriesStop, stopPhrases, tryPrompt } from '../../src/lib/content.ts';
import { CAVEATS_HEADING, caveatNotes, commandExcerpt, CUT, HOME_COMMAND, HOME_LINES, logSpans, outputExcerpt, typedPrompt } from '../../src/lib/demos.ts';
import { firstRef, panelFindings, coverageGaps } from '../../src/lib/findings.ts';
import { getRepository, openingLines } from '../../src/lib/repo/index.ts';

const lines = (n: number) => Array.from({ length: n }, (_, i) => `line ${i + 1}`).join('\n');

describe("the first lines of a SKILL.md on the home page", () => {
  test('end where a paragraph does, or stop the build', () => {
    expect(openingLines('a\nb\n\nc\n', 2, 'x.md')).toEqual(['a', 'b']);
    expect(openingLines('a\nb\n\nc\n', 4, 'x.md')).toEqual(['a', 'b', '', 'c']);
    for (const count of [1, 3]) expect(() => openingLines('a\nb\n\nc\n', count, 'x.md'), String(count)).toThrow(`x.md: an excerpt of its first ${count} lines ends where no paragraph does.`);
    // A heading, a heading's underline or a rule, as at the end of the front matter, is no paragraph, though a blank line follows it.
    const skill = '---\nname: x\n---\n\n# X\n\nText.\n\nY\n=\n\n* * *\n\nMore.\n';
    for (const count of [3, 5, 10, 12]) expect(() => openingLines(skill, count, 'x.md'), String(count)).toThrow('ends where no paragraph does');
    expect(openingLines(skill, 7, 'x.md').at(-1)).toBe('Text.');
    expect(openingLines(skill, 14, 'x.md').at(-1)).toBe('More.');
  });
});

describe("a step's output on the home page", () => {
  test('is whole when it is short enough', () => {
    expect(outputExcerpt(lines(3), undefined, 'x')).toEqual({ lines: ['line 1', 'line 2', 'line 3'], problems: [] });
  });

  test('shows the ranges it is given, with a cut mark for each gap and at the end', () => {
    const { lines: shown, problems } = outputExcerpt(lines(30), [[1, 2], [5, 5]], 'x');
    expect(problems).toEqual([]);
    expect(shown).toEqual(['line 1', 'line 2', CUT, 'line 5', CUT]);
  });

  test('marks a cut before the first range too, and none after a range that reaches the end', () => {
    expect(outputExcerpt(lines(30), [[3, 4], [29, 30]], 'x')).toEqual({ lines: [CUT, 'line 3', 'line 4', CUT, 'line 29', 'line 30'], problems: [] });
  });

  test('asks for ranges when a long output has none', () => {
    expect(outputExcerpt(lines(HOME_LINES + 1), undefined, 'ci step 4').problems).toEqual([expect.stringMatching(/^ci step 4: the output has 13 lines, more than the 12/)]);
  });

  test('refuses ranges out of order, overlapping, past the end, or showing too many lines', () => {
    expect(outputExcerpt(lines(30), [[5, 4]], 'x').problems).toHaveLength(1);
    expect(outputExcerpt(lines(30), [[1, 5], [5, 6]], 'x').problems).toHaveLength(1);
    expect(outputExcerpt(lines(30), [[29, 31]], 'x').problems).toEqual([expect.stringMatching(/lines 29 to 31 run past the end of the output, which has 30 lines/)]);
    expect(outputExcerpt(lines(30), [[1, HOME_LINES + 1]], 'x').problems).toEqual([expect.stringMatching(/more than the 12/)]);
  });
});

describe("a step's command on the home page", () => {
  test('is whole when it is short', () => {
    expect(commandExcerpt('git status')).toBe('git status');
  });

  test('keeps three lines and marks the rest as cut', () => {
    expect(commandExcerpt('a\nb\nc\nd')).toBe(`a\nb\nc\n${CUT}`);
  });

  test('is cut after its last whole statement within the limit', () => {
    const command = `cd /tmp/work && ${'x'.repeat(60)} --flag; ${'y'.repeat(HOME_COMMAND)}`;
    const cut = commandExcerpt(command);
    expect(cut.endsWith(` ${CUT}`)).toBe(true);
    expect(cut).toBe(`cd /tmp/work && ${'x'.repeat(60)} --flag; ${CUT}`);
  });

  test('is cut at a word when no statement ends late enough', () => {
    const command = `echo ${'word '.repeat(50)}`;
    const cut = commandExcerpt(command);
    expect(cut.length).toBeLessThanOrEqual(HOME_COMMAND + 2);
    expect(cut).toMatch(/word …$/);
  });
});

describe('a prompt as typed', () => {
  test('keeps its slash or dollar sign, the skill and the rest', () => {
    expect(typedPrompt('/ci Diagnose the failed run.')).toEqual({ prefix: '/', skill: 'ci', text: 'Diagnose the failed run.' });
    expect(typedPrompt('$panel Review this.')).toEqual({ prefix: '$', skill: 'panel', text: 'Review this.' });
    expect(typedPrompt('/prune')).toEqual({ prefix: '/', skill: 'prune', text: '' });
  });

  test('is refused when it does not start with a skill', () => {
    expect(typedPrompt('Use the ci skill.')).toBeNull();
    expect(typedPrompt('/ ci')).toBeNull();
  });
});

describe('the notes under the caveats heading of the recordings README', () => {
  test('are its bullets, each with its wrapped lines joined, up to the next heading', () => {
    const text = `# Runs\n\n- Not a caveat.\n\n## ${CAVEATS_HEADING}\n\n- **ci.** One\n  wrapped note.\n- Another.\n\n## Later\n\n- Not a caveat either.\n`;
    expect(caveatNotes(text)).toEqual(['**ci.** One wrapped note.', 'Another.']);
    expect(caveatNotes(`# Runs\n\n## ${CAVEATS_HEADING}\n\n- Last.\n`)).toEqual(['Last.']);
  });

  test('are missing, not empty, when the heading is gone', () => {
    expect(caveatNotes('# Runs\n\n- **ci.** A note.\n')).toBeNull();
  });

  test('are bullets marked with -, * or +, with Windows line endings too', () => {
    expect(caveatNotes(`## ${CAVEATS_HEADING}\r\n\r\n- One.\r\n* Two,\r\n  wrapped.\r\n+ Three.\r\n`)).toEqual(['One.', 'Two, wrapped.', 'Three.']);
  });

  test('end a note at a smaller heading, even with no blank line or paragraph before it', () => {
    expect(caveatNotes(`## ${CAVEATS_HEADING}\n\n- One.\n### Smaller\nNor this.\n`)).toEqual(['One.']);
  });

  test('keep a paragraph set in under a bullet, and leave out one after the list and a smaller heading', () => {
    const text = `## ${CAVEATS_HEADING}\n\n- One.\n\n  More of one.\n\nNot a note,\nnor this.\n\n### Smaller\nNor this.\n\n- Two.\n\n## Later\n\n- Not a caveat.\n`;
    expect(caveatNotes(text)).toEqual(['One. More of one.', 'Two.']);
  });
});

describe("the labeled stretches of a run's log", () => {
  const readme = (note: string) => `# Runs\n\n## ${CAVEATS_HEADING}\n\n- **ci.** ${note}\n`;

  test('come from the words of the recording notes', () => {
    const { spans, problems } = logSpans(readme('Entries 3 to 5 re-check the numbers against saved files.'), 'ci', 10);
    expect(problems).toEqual([]);
    expect(spans).toEqual([expect.objectContaining({ from: 3, to: 5, label: 'Re-checks' })]);
  });

  test('named in other words are a problem, not silently unmarked', () => {
    const { spans, problems } = logSpans(readme('Entries 3 to 5 were checked again by hand.'), 'ci', 10);
    expect(spans).toEqual([]);
    expect(problems).toEqual([expect.stringMatching(/names entries 3 to 5 in words the site does not read/)]);
  });

  test('come from a note wrapped over lines too', () => {
    const { spans, problems } = logSpans(readme('Entries 3 to 5 re-check\n  the numbers against saved files.'), 'ci', 10);
    expect(problems).toEqual([]);
    expect(spans).toEqual([expect.objectContaining({ from: 3, to: 5 })]);
  });

  test('named with a dash or with "through" are a problem too, not silently unmarked', () => {
    for (const words of ['Entries 3-5 were checked again by hand.', 'Entries 3 \u2013 5 were checked again by hand.', 'Entry 3 through 5 was checked again by hand.']) {
      expect(logSpans(readme(words), 'ci', 10).problems).toEqual([expect.stringMatching(/names entries 3 to 5 in words the site does not read/)]);
    }
  });

  test('are compared by their numbers, so a range written with a leading zero is still the marked one', () => {
    const { spans, problems } = logSpans(readme('Entries 03 to 05 re-check the numbers against saved files.'), 'ci', 10);
    expect(problems).toEqual([]);
    expect(spans).toEqual([expect.objectContaining({ from: 3, to: 5 })]);
  });

  test('come only from the note headed with the folder', () => {
    expect(logSpans(`## ${CAVEATS_HEADING}\n\n- **cid.** Entries 3 to 5 re-check the numbers against saved files.\n`, 'ci', 10)).toEqual({ spans: [], problems: [] });
  });

  test('outside the log are a problem', () => {
    expect(logSpans(readme('Entries 8 to 12 re-check the numbers against saved files.'), 'ci', 10).problems).toEqual([expect.stringMatching(/not steps of the log, which has 10/)]);
  });
});

describe('the stopping words in an example prompt', () => {
  const phrases = stopPhrases(getRepository());

  test('are found with a few words between them, ignoring case and hyphens', () => {
    expect(carriesStop('Fix issue #42 and leave the PR open.', ['leave open'])).toBe(true);
    expect(carriesStop('Fix it, LOCAL-ONLY.', ['local only'])).toBe(true);
    expect(carriesStop('Fix issue #42.', ['leave open'])).toBe(false);
    expect(carriesStop('Leave it all as it is, then open a PR.', ['leave open'])).toBe(false);
  });

  test('are in the prompt offered for every skill that can push and merge', () => {
    const repo = getRepository();
    const publishers = repo.skills.filter((skill) => skill.catalog.reach === 'publishes');
    expect(publishers.length).toBeGreaterThan(0);
    for (const skill of publishers) {
      const { skill: name, text } = tryPrompt(repo, skill);
      expect(carriesStop(`${name} ${text}`, phrases), skill.name).toBe(true);
    }
  });
});

describe('reading the recorded reports strictly', () => {
  test('a code reference that ends before it starts is refused', () => {
    expect(() => firstRef('`install.py:20-12`')).toThrow(/ends before it starts/);
  });

  test('a finding in another shape stops the build instead of going missing', () => {
    const report = '## Findings\n\n1. **One.** See `install.py:1`.\n2. Two, not bold. See `install.py:2`.\n\nAll are low severity. Checked.\n\n## What was not verified\n\n- **Windows.** Not run.\n';
    expect(() => panelFindings(report)).toThrow(/1 line that looks like panel findings, but not in the shape the site reads: 2\. Two, not bold/);
  });

  test('a finding numbered with a parenthesis, or set in, is caught too', () => {
    for (const item of ['2) **Two.** See `install.py:2`.', '  2. **Two.** See `install.py:2`.']) {
      const report = `## Findings\n\n1. **One.** See \`install.py:1\`.\n${item}\n\nAll are low severity. Checked.\n\n## What was not verified\n\n- **Windows.** Not run.\n`;
      expect(() => panelFindings(report), item).toThrow(/1 line that looks like panel findings, but not in the shape/);
    }
  });

  test('a note for a finding the report does not have stops the build', () => {
    const report = '## Findings\n\n1. **One.** See `install.py:1`.\n\nAll are low severity. Checked.\n\n## What was not verified\n\n- **Windows.** Not run.\n';
    expect(() => panelFindings(report, { 7: 'Seven.' })).toThrow(/panel finding 7, which the report does not have/);
  });

  test('a smaller gap whose row lost a cell stops the build', () => {
    const answer = '## Answer\n\n1. **Gap one.**\n\nEach of the two was confirmed three ways. By hand.\n';
    const ranked = '## Confirmed gaps, ranked\n\n### 1. Gap one\n- **Code:** `install.py:3`\n\n| # | Gap | Code |\n| --- | --- | --- |\n| 2 | Gap two. |\n';
    const notVerified = '## Not verified\n\n- **Sampling.** Some.\n';
    expect(() => coverageGaps(`${answer}\n${ranked}\n${notVerified}`)).toThrow(/1 line that looks like rows of smaller gaps, but not in the shape the site reads: \| 2 \| Gap two\. \|/);
  });

  test('a row of smaller gaps without spaces is caught, and so is a count the report gets wrong', () => {
    const notVerified = '## Not verified\n\n- **Sampling.** Some.\n';
    const ranked = (row: string) => `## Confirmed gaps, ranked\n\n### 1. Gap one\n- **Code:** \`install.py:3\`\n\n| # | Gap | Code |\n| --- | --- | --- |\n${row}\n`;
    const answer = (count: string) => `## Answer\n\n1. **Gap one.**\n\nEach of the ${count} was confirmed three ways. By hand.\n`;
    expect(() => coverageGaps(`${answer('two')}\n${ranked('|2|Gap two.|`install.py:4`|')}\n${notVerified}`)).toThrow(/1 line that looks like rows of smaller gaps/);
    const two = ranked('| 2 | Gap two. | `install.py:4` |');
    expect(() => coverageGaps(`${answer('three')}\n${two}\n${notVerified}`)).toThrow(/each of the three gaps was confirmed, but the site read 2/);
    expect(() => coverageGaps(`${answer('3')}\n${two}\n${notVerified}`)).toThrow(/each of the 3 gaps was confirmed, but the site read 2/);
    expect(coverageGaps(`${answer('2')}\n${two}\n${notVerified}`).gaps.map((gap) => gap.number)).toEqual([1, 2]);
  });
});
