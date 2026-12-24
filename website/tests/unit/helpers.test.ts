import { mkdirSync, mkdtempSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { describe, expect, test } from 'vitest';
import { codeBreaksHtml, codeWords, commandLinesHtml, keepWhole, needsBreaks, shellWords, WHOLE_NAME } from '../../src/lib/code-breaks.ts';
import { quoteLink } from '../../src/lib/quotes.ts';
import { pagesWithPlaceholders, refusesPlaceholders } from '../../src/lib/release.ts';
import { loadCatalog, normalize, quoteLines } from '../../src/lib/repo/catalog.ts';
import { readText, repoRoot } from '../../src/lib/repo/files.ts';
import { linesUrl, notACheckout, releaseTags, sourceUrl } from '../../src/site.ts';
import { about, capitalize, escapeHtml, listJoin, numberWord, plural } from '../../src/lib/text.ts';
import { parseDataYaml } from '../../src/lib/yaml-data.ts';

describe('text helpers', () => {
  test('write small numbers as words and larger ones as digits', () => {
    expect([0, 5, 12, 13, 17].map(numberWord)).toEqual(['zero', 'five', 'twelve', '13', '17']);
  });

  test('join lists the way a sentence would', () => {
    expect(listJoin([])).toBe('');
    expect(listJoin(['ci'])).toBe('ci');
    expect(listJoin(['ci', 'panel'])).toBe('ci and panel');
    expect(listJoin(['ci', 'panel', 'prune'], 'or')).toBe('ci, panel or prune');
  });

  test('round counts that change with every edit, and pluralize', () => {
    expect(about(21_782)).toBe('about 21,800');
    expect(about(441)).toBe('about 400');
    expect(plural(1, 'line')).toBe('1 line');
    expect(plural(1_204, 'line')).toBe('1,204 lines');
    expect(plural(2, 'Codex', 'Codexes')).toBe('2 Codexes');
    expect(capitalize('five tiers')).toBe('Five tiers');
  });
});

describe('release tags', () => {
  test('are v1, v1.2 or v1.2.3, never a pre-release or another tag', () => {
    expect(releaseTags('v0.9\nv1\nv1.2\nv1.2.3\nv1.2.3-rc.1\nv2-beta\nskills-latest\n')).toEqual(['v0.9', 'v1', 'v1.2', 'v1.2.3']);
  });

  test('are none, without an error, when there is no git or no checkout to ask', () => {
    expect(notACheckout(Object.assign(new Error('spawnSync git ENOENT'), { code: 'ENOENT' }))).toBe(true);
    expect(notACheckout({ stderr: 'fatal: not a git repository (or any of the parent directories): .git\n' })).toBe(true);
    expect(notACheckout({ status: 128, stderr: 'fatal: unable to access the repository\n' })).toBe(false);
    // Anything thrown that is not an object, such as null or a string, is a real failure, not a missing checkout.
    expect(notACheckout(null)).toBe(false);
    expect(notACheckout('fatal: not a git repository')).toBe(false);
  });
});

describe('the YAML loader for the site data', () => {
  test('reads values, quoted #s and comment lines', () => {
    const text = ["# A comment on its own line is fine.", "prompt: 'deliver Fix issue #42.'", 'count: 3', ''].join('\n');
    expect(parseDataYaml(text, 'data.yaml')).toEqual({ prompt: 'deliver Fix issue #42.', count: 3 });
  });

  test('stops on a # that YAML would read as a comment, naming the file and line', () => {
    const text = ['name: ci', 'prompt: deliver Fix issue #42.', ''].join('\n');
    expect(() => parseDataYaml(text, 'data.yaml')).toThrow(
      'data.yaml:2: "#42." after "deliver Fix issue" is a YAML comment, not part of the value. Quote the value if the # belongs to it.',
    );
  });

  test('stops on a syntax error, naming the file', () => {
    expect(() => parseDataYaml('a: [1, 2\n', 'data.yaml')).toThrow(/^data\.yaml: /);
  });
});

describe('where code may break across lines', () => {
  const removal = 'find ~/.agents/skills ~/.claude/skills -maxdepth 1 -type l -lname "$(pwd -P)/skills/*" -print -delete';

  test('between shell words, keeping quoted arguments and option values together', () => {
    expect(shellWords(`echo 'a b' "c d" e`)).toEqual(['echo', "'a b'", '"c d"', 'e']);
    expect(codeWords(removal).map((pieces) => pieces.join(''))).toEqual([
      'find',
      '~/.agents/skills',
      '~/.claude/skills',
      '-maxdepth 1',
      '-type l',
      '-lname "$(pwd -P)/skills/*"',
      '-print',
      '-delete',
    ]);
  });

  test('after a slash in a path, but never right after a leading /, ~/ or ./', () => {
    expect(codeWords('~/.gemini/config/skills')).toEqual([['~/.gemini/', 'config/', 'skills']]);
    expect(codeWords('/ci Diagnose')).toEqual([['/ci'], ['Diagnose']]);
    expect(codeWords('git clone https://github.com/jesselpalmer/codepail.git')[2]).toEqual(['https://github.com/', 'jesselpalmer/', 'codepail.git']);
  });

  test('after an underscore or a dot in a long name, but not before a short extension', () => {
    expect(codeWords('test_unknown_agent_writes_nothing')).toEqual([['test_', 'unknown_', 'agent_', 'writes_', 'nothing']]);
    expect(codeWords('test_frontmatter_matches_parser.py')).toEqual([['test_', 'frontmatter_', 'matches_', 'parser.py']]);
    expect(codeWords('--dry-run')).toEqual([['--dry-run']]);
  });

  test('keeps the text exactly, so what is copied is the command', () => {
    for (const text of [removal, 'a  b', ' lead', 'x/y/z']) {
      expect(codeWords(text).map((pieces) => pieces.join('')).join(' ')).toBe(text);
    }
  });

  test('splits only code that may not fit a line', () => {
    expect(needsBreaks('--dry-run')).toBe(false);
    expect(needsBreaks('SKILL.md')).toBe(false);
    expect(needsBreaks('python3 install.py')).toBe(true);
    expect(needsBreaks('skills/ci/SKILL.md')).toBe(true);
    expect(needsBreaks('test_unknown_agent_writes_nothing')).toBe(true);
  });

  test('renders escaped pieces, unbreakable unless too long for any line', () => {
    expect(codeBreaksHtml('a <b> ~/x/y')).toBe('<span class="nw">a</span> <span class="nw">&lt;b&gt;</span> <span class="nw">~/x/</span><wbr><span class="nw">y</span>');
    expect(codeBreaksHtml('e24d438bb0f41e2becd8b073a3bcb56cf84fd046')).toBe('<span class="nw-long">e24d438bb0f41e2becd8b073a3bcb56cf84fd046</span>');
    expect(escapeHtml(`"a" & <b>`)).toBe('&quot;a&quot; &amp; &lt;b&gt;');
  });

  test('ends every command but the last in a newline, so that Firefox copies them as separate lines', () => {
    const line = (inside: string) => `<span class="cmd-line"><span class="ps" aria-hidden="true">$ </span>${inside}</span>`;
    expect(commandLinesHtml(['ls', 'pwd'])).toBe(line('<span class="nw">ls</span>\n') + line('<span class="nw">pwd</span>'));
  });

  test('keeps each flag and hyphenated name in a sentence on one line, and only those', () => {
    const sentence = ' Cover the two highest-risk gaps, then run --dry-run or -v with do-the-things.';
    const pieces = keepWhole(sentence);
    expect(pieces.filter((piece) => piece.whole).map((piece) => piece.text)).toEqual(['highest-risk', '--dry-run', '-v', 'do-the-things.']);
    expect(pieces.map((piece) => piece.text).join('')).toBe(sentence);
    // The text between names comes back as one piece, never one piece per word or space.
    expect(pieces.every((piece, i) => i === 0 || piece.whole || pieces[i - 1]?.whole)).toBe(true);
    // A dash between words, a negative number and a name longer than WHOLE_NAME are left to wrap.
    const longest = `${'a'.repeat(WHOLE_NAME - 2)}-b`;
    const long = `a${longest}`;
    expect(keepWhole(longest)).toEqual([{ text: longest, whole: true }]);
    expect(keepWhole(`Stop - now, at -1 or ${long}`)).toEqual([{ text: `Stop - now, at -1 or ${long}`, whole: false }]);
    expect(keepWhole('')).toEqual([]);
  });
});

describe('finding the lines that hold a quote', () => {
  const file = ['# Title', '', 'Stay read-only. Do not edit', 'files or trackers.', ''].join('\n');

  test('on one line, or across a line break', () => {
    expect(quoteLines(file, 'Stay read-only.')).toEqual({ line: 3, endLine: 3 });
    expect(quoteLines(file, 'Do not edit files or trackers.')).toEqual({ line: 3, endLine: 4 });
  });

  test('not at all when the file no longer says it', () => {
    expect(quoteLines(file, 'Edit anything.')).toBeUndefined();
    expect(quoteLines(file, '  ')).toBeUndefined();
  });
});

describe('the link beside a quote', () => {
  const root = repoRoot();
  const ci = { quote: readText(root, 'skills/ci/SKILL.md').split('\n').find((line) => line.length > 40) ?? '', source: 'skills/ci/SKILL.md' };

  test('goes to the lines that hold it', () => {
    const lines = quoteLines(readText(root, ci.source), ci.quote);
    expect(lines).toBeDefined();
    expect(quoteLink(root, ci)).toEqual({ href: linesUrl(ci.source, lines?.line ?? 0, lines?.endLine ?? 0), where: `line ${lines?.line}` });
  });

  test('goes to the whole file when the file no longer holds the quote, or is gone', () => {
    expect(quoteLink(root, { quote: 'Words no skill says.', source: ci.source })).toEqual({ href: sourceUrl(ci.source), where: undefined });
    expect(quoteLink(root, { quote: 'Anything.', source: 'skills/gone/SKILL.md' })).toEqual({ href: sourceUrl('skills/gone/SKILL.md'), where: undefined });
  });

  test('goes to the whole file, without reading it, when a claim may not cite it, even a file that holds the quote', () => {
    // checkCatalog reports these; the link only has to keep a dev server rendering. In a throwaway
    // repository, so the test reads no file outside the inputs and website/.
    const tmp = mkdtempSync(path.join(tmpdir(), 'codepail-quote-links-'));
    try {
      for (const folder of ['website', 'skills/ci', 'tests']) mkdirSync(path.join(tmp, folder), { recursive: true });
      writeFileSync(path.join(tmp, 'AGENTS.md'), 'Held here.\n');
      writeFileSync(path.join(tmp, 'LICENSE'), 'Held here.\n');
      writeFileSync(path.join(tmp, 'website', 'README.md'), 'Held here.\n');
      symlinkSync(path.join('..', 'LICENSE'), path.join(tmp, 'tests', 'license.md'));
      for (const source of ['AGENTS.md', 'website/README.md', 'skills/ci', 'tests/license.md']) {
        expect(quoteLink(tmp, { quote: 'Held here.', source }), source).toEqual({ href: sourceUrl(source), where: undefined });
      }
      // The file the link leads to is citable itself.
      expect(quoteLink(tmp, { quote: 'Held here.', source: 'LICENSE' })).toEqual({ href: linesUrl('LICENSE', 1, 1), where: 'line 1' });
    } finally {
      rmSync(tmp, { recursive: true, force: true });
    }
  });
});

describe('every quote the site shows', () => {
  /** Each { quote, source } pair anywhere in skills.yaml, with where it sits. */
  const evidence: { at: string; quote: string; source: string }[] = [];
  const walk = (value: unknown, at: string) => {
    if (Array.isArray(value)) value.forEach((item, i) => walk(item, `${at}[${i}]`));
    else if (value !== null && typeof value === 'object') {
      const record = value as Record<string, unknown>;
      if (typeof record['quote'] === 'string' && typeof record['source'] === 'string') {
        evidence.push({ at, quote: record['quote'], source: record['source'] });
      }
      for (const [key, inner] of Object.entries(record)) walk(inner, at === '' ? key : `${at}.${key}`);
    }
  };
  walk(loadCatalog(), '');

  test('links to exactly the lines that hold it', () => {
    expect(evidence.length).toBeGreaterThan(40);
    const root = repoRoot();
    for (const { at, quote, source } of evidence) {
      const raw = readText(root, source);
      const lines = quoteLines(raw, quote);
      expect(lines, `${at} in ${source}`).toBeDefined();
      if (lines === undefined) continue;
      const span = (from: number, to: number) => normalize(raw.split('\n').slice(from - 1, to).join('\n'));
      const target = normalize(quote);
      expect(span(lines.line, lines.endLine), at).toContain(target);
      if (lines.endLine > lines.line) {
        expect(span(lines.line + 1, lines.endLine), at).not.toContain(target);
        expect(span(lines.line, lines.endLine - 1), at).not.toContain(target);
      }
    }
  });
});

describe('placeholders before a release', () => {
  test('are found on every built page that shows one', () => {
    const dist = mkdtempSync(path.join(tmpdir(), 'codepail-dist-'));
    try {
      mkdirSync(path.join(dist, 'skills'));
      writeFileSync(path.join(dist, 'index.html'), '<p><span class="todo">[personal site]</span></p>');
      writeFileSync(path.join(dist, 'skills', 'ci.html'), '<p class="lead todo">To come</p>');
      writeFileSync(path.join(dist, 'about.html'), '<p>The word todo in prose, and class="todos" or class="to-do".</p>');
      expect(pagesWithPlaceholders(dist)).toEqual(['index.html', 'skills/ci.html']);
    } finally {
      rmSync(dist, { recursive: true, force: true });
    }
  });

  test('stop production builds and CI, which tests what a merge to main deploys, and no other build', () => {
    expect(refusesPlaceholders({ VERCEL_ENV: 'production' })).toBe(true);
    expect(refusesPlaceholders({ GITHUB_ACTIONS: 'true' })).toBe(true);
    expect(refusesPlaceholders({ VERCEL_ENV: 'preview', GITHUB_ACTIONS: 'true' })).toBe(true);
    expect(refusesPlaceholders({ VERCEL_ENV: 'preview' })).toBe(false);
    // What a Vercel preview build really has: Vercel sets CI too, so CI alone must not count.
    expect(refusesPlaceholders({ VERCEL: '1', CI: '1', VERCEL_ENV: 'preview' })).toBe(false);
    expect(refusesPlaceholders({ VERCEL_ENV: 'development' })).toBe(false);
    expect(refusesPlaceholders({ GITHUB_ACTIONS: 'false' })).toBe(false);
    expect(refusesPlaceholders({})).toBe(false);
  });
});
