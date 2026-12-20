import { readFileSync } from 'node:fs';
import path from 'node:path';
import { describe, expect, test } from 'vitest';
import { installerFacts, installationOrder, parseRequirements } from '../../src/lib/repo/installer.ts';

const source = readFileSync(path.resolve('..', 'install.py'), 'utf8');
const lines = source.split('\n');

/** A small installer with one mkdir and one symlink, as the site describes, plus the given lines. */
const installer = (...extra: string[]) =>
  ['import os', 'from pathlib import Path', 'Path(target).mkdir(parents=True)', 'Path(link).symlink_to(source)', ...extra, ''].join('\n');

describe("what the site says about install.py", () => {
  test('holds for the installer in this repository', () => {
    const facts = installerFacts(source);
    expect(facts.problems).toEqual([]);
    expect(lines[facts.mkdirLine - 1]).toMatch(/\.mkdir\(/);
    expect(lines[facts.symlinkLine - 1]).toMatch(/\.symlink_to\(/);
    expect(facts.lines).toBe(lines.length - 1);
    expect(facts.imports).toContain('pathlib');
  });

  test('counts only the one mkdir and the one symlink, and ignores comments and os.devnull', () => {
    const facts = installerFacts(installer('# Path(other).mkdir() in a comment', 'fd = os.open(os.devnull, os.O_WRONLY)'));
    expect(facts.problems).toEqual([]);
    expect([facts.mkdirLine, facts.symlinkLine]).toEqual([3, 4]);
  });

  test.each([
    ['a network import', 'import urllib.request', /install\.py:5 imports urllib\. The site says the installer makes no network requests\./],
    ['another program', 'subprocess.run(["git", "pull"])', /install\.py:5 may start another program\./],
    ['a second mkdir', 'os.makedirs(other)', /install\.py has 2 mkdir calls \(lines 3, 5\)\. The site names exactly one\./],
    ['a file write', 'Path(log).write_text("done")', /install\.py has a file write on line 5\./],
    ['a delete', 'shutil.rmtree(old)', /install\.py has a delete on line 5\./],
  ])('reports %s', (_name, line, problem) => {
    expect(installerFacts(installer(line)).problems).toEqual([expect.stringMatching(problem)]);
  });

  test('reports an installer with no symlink call', () => {
    expect(installerFacts('import os\nPath(target).mkdir()\n').problems).toEqual([
      'install.py has 0 symlink calls (lines none). The site names exactly one.',
    ]);
  });
});

describe("install.py's REQUIRES map", () => {
  const requires = (...entries: string[]) => `REQUIRES = {\n${entries.join('\n')}\n}\n`;

  test('reads each skill and what it needs', () => {
    const map = parseRequirements(requires('    "ci": ("panel",),', '    "panel": (),'));
    expect([...map]).toEqual([
      ['ci', ['panel']],
      ['panel', []],
    ]);
    expect(installationOrder(map, ['ci'])).toEqual(['panel', 'ci']);
  });

  test.each([
    ['no map', 'SKILLS = {}\n', 'Could not find the REQUIRES map in install.py.'],
    ['a skill twice', requires('    "ci": (),', '    "ci": (),'), 'install.py lists ci twice in REQUIRES.'],
    ['an unknown prerequisite', requires('    "ci": ("panel",),'), 'install.py REQUIRES: ci needs panel, which has no entry of its own.'],
    ['an entry it cannot read', requires('    "ci": (),', '    "panel": [],'), 'install.py REQUIRES has entries this parser could not read.'],
  ])('stops on %s', (_name, text, message) => {
    expect(() => parseRequirements(text)).toThrow(message);
  });

  test('stops on a circular dependency', () => {
    const map = parseRequirements(requires('    "a": ("b",),', '    "b": ("a",),'));
    expect(() => installationOrder(map, ['a'])).toThrow('Circular skill dependency at a');
  });
});
