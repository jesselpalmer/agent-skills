import { spawnSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { describe, expect, test } from 'vitest';
import { CHECKED_IMPORTS, installerFacts, installerText, installationOrder, parseRequirements } from '../../src/lib/repo/installer.ts';

const source = readFileSync(path.resolve('..', 'install.py'), 'utf8');
const lines = source.split('\n');

/** A small installer with one mkdir and one symlink, as the site describes, plus the given lines. */
const installer = (...extra: string[]) =>
  ['import os', 'from pathlib import Path', 'Path(target).mkdir(parents=True)', 'Path(link).symlink_to(source)', ...extra, ''].join('\n');

describe("what the site says about install.py", () => {
  test('holds for the installer in this repository', () => {
    const facts = installerFacts(source);
    expect(facts.problems).toEqual([]);
    expect(lines[(facts.mkdirLine ?? 0) - 1]).toMatch(/\.mkdir\(/);
    expect(lines[(facts.symlinkLine ?? 0) - 1]).toMatch(/\.symlink_to\(/);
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
    ['a network import inside a function', '    import socket', /install\.py:5 imports socket\./],
    ['a network import in a list', 'import re, socket', /install\.py:5 imports socket\./],
    ['a network import after a semicolon', 'x = "#"; import socket', /install\.py:5 imports socket\./],
    ['a network import continued on the next line', 'import re, \\\n    socket', /install\.py:5 imports socket\./],
    ['a module nobody has checked', 'import json', /install\.py:5 imports json, which the site's checks don't cover\./],
    ['os under another name', 'import os as o', /install\.py:5 imports os as o\. The checks for disk changes and other programs look for "os\."/],
    ['names taken from os', 'from os import system', /install\.py:5 imports names from os\./],
    ['a relative import', 'from . import helpers', /install\.py:5 has an import this check can't read: \./],
    ['a module loaded by name', 'mod = __import__("socket")', /install\.py:5 loads a module or runs code by name at run time/],
    ['another program', 'subprocess.run(["git", "pull"])', /install\.py:5 may start another program\./],
    ['a second mkdir', 'os.makedirs(other)', /install\.py has 2 mkdir calls \(lines 3, 5\)\. The site names exactly one\./],
    ['a file write', 'Path(log).write_text("done")', /install\.py has a file write on line 5\./],
    ['a delete', 'shutil.rmtree(old)', /install\.py has a delete on line 5\./],
    ['a rename by Path.replace', 'Path(old).replace(Path(new, "x"))', /install\.py has a rename on line 5\./],
    // A comment ends at its line, as in Python, though its last character is a backslash.
    ['a network import after a comment that ends in a backslash', '# Windows: C:\\\nimport socket', /install\.py:6 imports socket\./],
    ['a rename after a comment that ends in a backslash', '# Windows: C:\\\nos.rename(a, b)', /install\.py has a rename on line 6\./],
    ['a network import after code whose comment ends in a backslash', 'x = 1  # C:\\\nimport socket', /install\.py:6 imports socket\./],
    // A string in three quotes that closes on its line, holding a quote, is read as one string.
    ['a network import after a string in three quotes and a comment that ends in a backslash', 'x = """5" disk"""  # C:\\\nimport socket', /install\.py:6 imports socket\./],
    ["a network import after a string in three quotes with an apostrophe", "x = '''it's'''  # C:\\\nimport socket", /install\.py:6 imports socket\./],
    ['a network import after a string in three quotes on the same line', 'x = """a" """; import socket', /install\.py:5 imports socket\./],
  ])('reports %s', (_name, line, problem) => {
    expect(installerFacts(installer(line)).problems).toEqual([expect.stringMatching(problem)]);
  });

  test.each([
    ['a string replace', 'name = name.replace("-", "_")'],
    ['an import named in a comment', 'x = 1  # import socket; import json'],
    ['an import the file already has', 'import os'],
  ])('leaves alone %s', (_name, line) => {
    const facts = installerFacts(installer(line));
    expect(facts.problems).toEqual([]);
    expect(facts.imports).toEqual(['os', 'pathlib']);
  });

  test('gives no line for a kind of change it finds more than once', () => {
    const facts = installerFacts(installer('os.makedirs(other)'));
    expect([facts.mkdirLine, facts.symlinkLine]).toEqual([null, 4]);
  });

  test('reports an installer with no symlink call', () => {
    expect(installerFacts('import os\nPath(target).mkdir()\n').problems).toEqual([
      'install.py has 0 symlink calls (lines none). The site names exactly one.',
    ]);
  });

  test("reads the same imports as Python's own parser, all from the standard library, which finds no call that runs code by name or starts a program", () => {
    // The checks above read lines; Python's parser reads the file as Python does, so the two must
    // agree on this installer, and every module must be one Python ships.
    const script = [
      'import ast, json, re, sys',
      'tree = ast.parse(open(sys.argv[1]).read())',
      '# What RUNTIME_CODE and OTHER_PROGRAMS look for in lines, found by the parser, which reads strings that span lines as Python does.',
      'calls = []',
      'for node in ast.walk(tree):',
      '    f = getattr(node, "func", None)',
      '    if isinstance(f, ast.Name) and f.id in ("exec", "eval", "compile", "__import__"): calls.append(f"{f.id}, line {node.lineno}")',
      '    if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id == "os" and re.match(r"(system|popen|exec|spawn|posix_spawn|fork)", f.attr): calls.append(f"os.{f.attr}, line {node.lineno}")',
      'found = []',
      'for node in sorted((n for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))), key=lambda n: n.lineno):',
      '    names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or "."]',
      '    for name in names:',
      '        top = name.split(".")[0]',
      '        if top not in found: found.append(top)',
      'print(json.dumps({"imports": found, "outside": [m for m in found if m not in sys.stdlib_module_names], "calls": calls}))',
    ].join('\n');
    const run = spawnSync('python3', ['-c', script, path.resolve('..', 'install.py')], { encoding: 'utf8' });
    expect(run.error).toBeUndefined();
    expect(run.status, run.stderr).toBe(0);
    const parsed = JSON.parse(run.stdout) as { imports: string[]; outside: string[]; calls: string[] };
    expect(installerFacts(source).imports).toEqual(parsed.imports);
    expect(parsed.outside).toEqual([]);
    expect(parsed.calls, 'the site says the installer starts no other program and runs no code by name').toEqual([]);
    expect(parsed.imports.every((name) => CHECKED_IMPORTS.has(name))).toBe(true);
  });
});

describe('install.py as the site reads it', () => {
  test('ends its lines with \\n, from \\r\\n too, as Python reads them', () => {
    expect(installerText('a = 1\r\nb = 2\n')).toBe('a = 1\nb = 2\n');
  });

  test.each([
    ['a carriage return alone', 'x = 1\n# note\rimport socket\n', 'install.py line 2 has a carriage return with no newline after it, which Python reads as a line end and the website does not. End its lines with \\n.'],
    ['a form feed, after which Python reads a line as not indented', 'AGENTS = {"claude": 1}\n    \fAGENTS["codex"] = 2\n', 'install.py line 2 has a form feed, which Python reads in ways the website does not.'],
    ['an encoding other than UTF-8', '#!/usr/bin/env python3\n# -*- coding: utf-7 -*-\n', 'install.py line 2 declares the encoding utf-7, and the website reads install.py as UTF-8 only.'],
  ])('refuses %s', (_name, text, message) => {
    expect(() => installerText(text)).toThrow(message);
  });

  test('takes an encoding line that Python reads as UTF-8, and one Python reads as a comment', () => {
    for (const name of ['utf-8', 'UTF8', 'utf_8', 'utf-8-unix', 'utf_8_sig', 'u8', 'utf', 'cp65001']) expect(installerText(`# -*- coding: ${name} -*-\nx = 1\n`), name).toContain('x = 1');
    // Past line 2, on line 2 after a line of code, or after a declaration on line 1.
    expect(installerText('#!/usr/bin/env python3\n"""Install."""\n# coding: latin-1\n')).toContain('latin-1');
    expect(installerText('import os\n# coding: latin-1\n')).toContain('latin-1');
    expect(installerText('# coding: utf-8\n# coding: latin-1\n')).toContain('latin-1');
    expect(() => installerText('# coding: latin-1\n# coding: utf-8\n')).toThrow('install.py line 1 declares the encoding latin-1');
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
