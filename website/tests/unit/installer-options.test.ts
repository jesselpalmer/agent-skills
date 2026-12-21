import { spawnSync } from 'node:child_process';
import path from 'node:path';
import { describe, expect, test } from 'vitest';
import { installerOption, installerOptions } from '../../src/lib/installer-options.ts';

/** A switch, which takes no value, so the call needs no metavar. */
const SWITCH = 'action="store_true"';

describe("the installer's options", () => {
  test("match what install.py --help shows: each option, its value's name, and its choices, each named in its help text", () => {
    // A wide terminal keeps each option on a line of its own, with its help after two spaces or on the next line.
    const run = spawnSync('python3', [path.resolve('..', 'install.py'), '--help'], { encoding: 'utf8', env: { ...process.env, COLUMNS: '1000' } });
    expect(run.status, run.stderr).toBe(0);
    const shown = [...run.stdout.matchAll(/^ {2}(-\S.*?)(?: {2,}|$)/gm)].map((m) => {
      const long = (m[1] ?? '').split(', ').find((part) => part.startsWith('--')) ?? '';
      const [, flag = '', takes = null] = /^(--[a-z][a-z-]*)(?: (.+))?$/.exec(long) ?? [];
      return { flag, takes };
    });
    const options = installerOptions();
    expect(options.map((o) => o.flag)).toEqual(shown.map((s) => s.flag).filter((flag) => flag !== '--help'));
    for (const { flag, takes } of shown.filter((s) => s.flag !== '--help')) {
      const option = installerOption(flag, options);
      const choices = /^\{(.*)\}$/.exec(takes ?? '')?.[1]?.split(',');
      expect(option.metavar, flag).toBe(choices === undefined ? takes : null);
      for (const choice of choices ?? []) expect(option.help, `${flag} ${choice}`).toMatch(new RegExp(`(?<![\\w-])${choice.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?![\\w-])`));
    }
  });

  test('are read from install.py with their help text', () => {
    const options = installerOptions();
    expect(options.map((o) => o.flag)).toEqual(['--agent', '--into', '--no-detect', '--dry-run']);
    expect(installerOption('--dry-run', options)).toEqual({ flag: '--dry-run', metavar: null, help: 'Check and preview without writing.' });
    expect(installerOption('--into', options).metavar).toBe('FOLDER');
    // --agent takes one of its choices, which its help text names.
    expect(installerOption('--agent', options)).toEqual({ flag: '--agent', metavar: null, help: expect.stringMatching(/^Also link into this agent's skills folder even if it was not detected: claude \(~\/\.claude\/skills\), .+ Repeatable\.$/) });
  });

  test('join adjacent string literals and refuse text they cannot know', () => {
    const source = [
      'parser.add_argument(',
      '    "--x",',
      `    ${SWITCH},`,
      '    help="One "',
      '    "two.",',
      ')',
      `parser.add_argument("--y", ${SWITCH}, help=f"Choose from {names}.")`,
      '',
    ].join('\n');
    expect(() => installerOptions(source)).toThrow(/help text of --y/);
    expect(installerOptions(source.split('\n').slice(0, 6).join('\n') + '\n')).toEqual([{ flag: '--x', metavar: null, help: 'One two.' }]);
  });

  test('take the long flag after a short one, read any parser object, and keep later arguments out of the help', () => {
    const source = [
      'group.add_argument("-f", "--force", action="store_true", help="Replace " "links.", metavar="NEVER")',
      'parser.add_argument("names", nargs="*", help="Positional, so not an option.")',
      '',
    ].join('\n');
    expect(installerOptions(source)).toEqual([{ flag: '--force', metavar: 'NEVER', help: 'Replace links.' }]);
  });

  test('refuse help text that is built rather than written, and read %% as argparse does', () => {
    const built = ['help="Install " + NAME + " now."', 'help="Default " "%(default)s."', 'help="Into " % DIR'].map((help) => `parser.add_argument("--x", ${SWITCH}, ${help})`);
    for (const line of built) expect(() => installerOptions(`${line}\n`), line).toThrow(/could not read the help text .*Keep it a plain string/);
    expect(installerOptions('parser.add_argument("--w", help="100%% local.", metavar="W")\n')).toEqual([{ flag: '--w', metavar: 'W', help: '100% local.' }]);
  });

  test('read \" and \\ in help text, and refuse any other escape, which only Python could read', () => {
    expect(installerOptions(`parser.add_argument("--q", ${SWITCH}, help="Say \\"hi\\" or \\\\.")\n`)).toEqual([{ flag: '--q', metavar: null, help: 'Say "hi" or \\.' }]);
    expect(() => installerOptions(`parser.add_argument("--n", ${SWITCH}, help="Two\\nlines.")\n`)).toThrow(/could not read the help text of --n \(help="Two\\nlines\."\)\. Keep it a plain string/);
  });

  test('end a call at the parenthesis that closes it, not at one in a comment or a string, and skip a call in a comment', () => {
    // Each parenthesis in a comment or a string is alone, so counting one would end a call early or never.
    const source = [
      '# parser.add_argument("--old", action="store_true", help="Gone.")',
      `parser.add_argument("--a", ${SWITCH}, help="First.")  # the first (of`,
      'parser.add_argument(',
      '    "--b",',
      `    ${SWITCH},  # a switch, no value :)`,
      '    help="Second :) and last.",',
      ')',
      'parser.add_argument("--into", metavar="FOLDER", help="A folder (any.")',
      '',
    ].join('\n');
    expect(installerOptions(source)).toEqual([
      { flag: '--a', metavar: null, help: 'First.' },
      { flag: '--b', metavar: null, help: 'Second :) and last.' },
      { flag: '--into', metavar: 'FOLDER', help: 'A folder (any.' },
    ]);
  });

  test('read past a string over several lines, and say where a call has no end the site can find', () => {
    const source = [`parser.add_argument("--x", ${SWITCH}, help="""Open (`, 'and close.""")', `parser.add_argument("--y", ${SWITCH}, help="Y.")`, ''].join('\n');
    expect(installerOptions(source)).toEqual([
      { flag: '--x', metavar: null, help: 'Open (\nand close.' },
      { flag: '--y', metavar: null, help: 'Y.' },
    ]);
    // A backslash before a newline goes on with the string, so its "(" is no code; the site still can't read it.
    expect(() => installerOptions(`parser.add_argument("--z", ${SWITCH}, help="Use (this \\\none.")\n`)).toThrow(/could not read the help text of --z/);
    // A single-quoted string goes on past one too.
    expect(installerOptions(`parser.add_argument("--s", ${SWITCH}, default='a (\\\nb', help="S.")\n`)).toEqual([{ flag: '--s', metavar: null, help: 'S.' }]);
    // Quotes inside a triple-quoted string are its text, not strings of their own, and so are three that a backslash escapes.
    expect(installerOptions(`parser.add_argument("--q", ${SWITCH}, help="""Say ""hi"" now.""")\n`)).toEqual([{ flag: '--q', metavar: null, help: 'Say ""hi"" now.' }]);
    expect(installerOptions(`parser.add_argument("--q", ${SWITCH}, help="""Say \\"""hi\\""" now.""")\n`)).toEqual([{ flag: '--q', metavar: null, help: 'Say """hi""" now.' }]);
    const docstring = `"""Quote \\""" here."""\nparser.add_argument("--a", ${SWITCH}, help="A.")\nparser.add_argument("--b", ${SWITCH}, help="B.")\n`;
    expect(installerOptions(docstring).map((o) => o.flag)).toEqual(['--a', '--b']);
    // A call inside a string is none.
    expect(installerOptions(`'''parser.add_argument("--fake", ${SWITCH}, help="No.")'''\nparser.add_argument("--real", ${SWITCH}, help="Yes.")\n`).map((o) => o.flag)).toEqual(['--real']);
    expect(() => installerOptions(`x = 1\nparser.add_argument("--w", ${SWITCH}, help="Open."\n`)).toThrow(/^install\.py line 2: the website found no "\)" that closes this add_argument call\./);
  });

  test("read only the call's own arguments, not those of a call, a list or a tuple inside it", () => {
    expect(installerOptions(`parser.add_argument("--x", type=make(a, help="Fake.", metavar="NOPE"), ${SWITCH}, help="Real.")\n`)).toEqual([{ flag: '--x', metavar: null, help: 'Real.' }]);
    expect(installerOptions(`parser.add_argument("--y", default=[lambda a, help="Fake.": a], ${SWITCH}, help="Real.")\n`)).toEqual([{ flag: '--y', metavar: null, help: 'Real.' }]);
  });

  test('refuse an option with no help text, and read help written with spaces around =', () => {
    expect(() => installerOptions('parser.add_argument("--s", action="store_true")\n')).toThrow(/--s has no help text/);
    expect(installerOptions(`parser.add_argument("--t", ${SWITCH}, help = "Spaced.")\n`)).toEqual([{ flag: '--t', metavar: null, help: 'Spaced.' }]);
  });

  test('read a metavar as they read help, and only a keyword argument, never text inside a string', () => {
    expect(installerOptions('parser.add_argument("--u", metavar = "FOLDER", help="Into.")\n')).toEqual([{ flag: '--u', metavar: 'FOLDER', help: 'Into.' }]);
    expect(() => installerOptions('parser.add_argument("--v", nargs=2, metavar=("A", "B"), help="Two.")\n')).toThrow(/could not read the metavar of --v \(metavar=\("A", "B"\)\)\. Keep it a plain string/);
    expect(installerOptions(`parser.add_argument("--w", ${SWITCH}, default="--help=no", help="Real.")\n`)).toEqual([{ flag: '--w', metavar: null, help: 'Real.' }]);
    // A comma before help= inside a string, double or single quoted, is still inside the string.
    expect(installerOptions(`parser.add_argument("--x", ${SWITCH}, default="a, help=no", help="Real.")\n`)).toEqual([{ flag: '--x', metavar: null, help: 'Real.' }]);
    expect(installerOptions(`parser.add_argument("--y", ${SWITCH}, default='a, help="Fake.", b', help="Real.")\n`)).toEqual([{ flag: '--y', metavar: null, help: 'Real.' }]);
    // An empty metavar shows no value's name, as for a switch.
    expect(installerOptions('parser.add_argument("--z", metavar="", help="Quiet.")\n')).toEqual([{ flag: '--z', metavar: null, help: 'Quiet.' }]);
  });

  test('read an argument after a comment, on its own line or at the end of the line before', () => {
    const source = [
      'parser.add_argument(',
      '    "--into",',
      '    action="append",  # repeatable',
      '    # The folder of any agent not listed above.',
      '    metavar="FOLDER",',
      '    # What --help says.',
      '    help="Also link into this folder."  # one sentence',
      '    " Repeatable.",',
      ')',
      '',
    ].join('\n');
    expect(installerOptions(source)).toEqual([{ flag: '--into', metavar: 'FOLDER', help: 'Also link into this folder. Repeatable.' }]);
  });

  test('refuse an option that takes a value with no metavar, unless it is a switch', () => {
    expect(() => installerOptions('parser.add_argument("--into", action="append", help="A folder.")\n')).toThrow(/--into takes a value but has no metavar, which the website shows after the flag/);
    expect(() => installerOptions('parser.add_argument("--into", help="A folder.")\n')).toThrow(/--into takes a value but has no metavar/);
    for (const action of ['"store_true"', '"store_false"', '"count"', 'argparse.BooleanOptionalAction', 'BooleanOptionalAction']) {
      expect(installerOptions(`parser.add_argument("--s", action=${action}, help="A switch.")\n`), action).toEqual([{ flag: '--s', metavar: null, help: 'A switch.' }]);
    }
    expect(() => installerOptions('parser.add_argument("--c", action=Custom, help="Its own.")\n')).toThrow(
      /can't tell whether --c takes a value from its action \(action=Custom\)\. It reads argparse's own actions written as strings, and BooleanOptionalAction\./,
    );
    expect(() => installerOptions('parser.add_argument("--b", action=MyBooleanOptionalAction, help="Its own.")\n')).toThrow(/can't tell whether --b takes a value from its action \(action=MyBooleanOptionalAction\)/);
  });

  test('or unless it takes one of its choices, every one of which its help text names as a word', () => {
    expect(installerOptions('parser.add_argument("--mode", choices=["fast", "slow"], help="Either fast or slow.")\n')).toEqual([{ flag: '--mode', metavar: null, help: 'Either fast or slow.' }]);
    expect(() => installerOptions('parser.add_argument("--mode", choices=["fast", "slow"], help="How to run.")\n')).toThrow(
      /--mode takes one of its choices and has no metavar, so the website shows its help text alone, which must name each choice\. It does not name "fast", "slow"\./,
    );
    // A choice is named as a whole word: not inside "install", "faster" or "all-in-one".
    for (const [choice, help] of [['all', 'Install.'], ['fast', 'Runs faster.'], ['all', 'An all-in-one setup.']]) {
      expect(() => installerOptions(`parser.add_argument("--a", choices=("${choice}",), help="${help}")\n`), help).toThrow(`It does not name "${choice}".`);
    }
    // And as it is written, though a pattern would read its + otherwise.
    expect(installerOptions('parser.add_argument("--lang", choices=["c++"], help="Use c++ here.")\n')).toEqual([{ flag: '--lang', metavar: null, help: 'Use c++ here.' }]);
  });

  test("read choices from a name that install.py's top level gives a dict, list or tuple of strings", () => {
    const names = 'AGENTS = {\n    "claude": Agent(".claude", ("a", "b")),  # the first, with commas: of its own\n    "codex": Agent(".codex", ()),\n}\nMODES = ("fast", "slow")\n';
    const option = (choices: string, help: string) => `${names}parser.add_argument("--agent", action="append", choices=${choices}, help="${help}")\n`;
    expect(installerOptions(option('(*AGENTS, "all")', 'claude, codex, or all.'))).toEqual([{ flag: '--agent', metavar: null, help: 'claude, codex, or all.' }]);
    expect(installerOptions(option('AGENTS', 'claude or codex.'))[0]?.help).toBe('claude or codex.');
    expect(installerOptions(option('[*MODES]', 'fast or slow.'))[0]?.help).toBe('fast or slow.');
    // An agent added to AGENTS that the help text leaves out stops the build.
    expect(() => installerOptions(option('(*AGENTS, "all")', 'claude, or all.'))).toThrow(/It does not name "codex"\./);
  });

  test("refuse choices written in a way the website can't read, though some of them are strings", () => {
    const agents = 'AGENTS = {"claude": 1, "codex": 2}\n';
    // ("all") is one string, whose letters argparse would take for the choices.
    for (const choices of ['sorted(AGENTS) + ["all"]', '[a for a in AGENTS if a != "x"]', '(*GONE, "all")', '("all", AGENTS)', '{"a": 1}', '("a") + ("b")', '("all")']) {
      expect(() => installerOptions(`${agents}parser.add_argument("--agent", choices=${choices}, help="a, b, all, x, claude, codex.")\n`), choices).toThrow(
        `--agent takes one of its choices (choices=${choices}), which the website can't read, and has no metavar.`,
      );
    }
    // Nor a name assigned twice, as anything but strings, or changed after it is assigned.
    const assignments = [
      'AGENTS = {"claude": 1}\nAGENTS = {"codex": 2}\n',
      'AGENTS = {NAME: 1}\n',
      'AGENTS = make()\n',
      'AGENTS = ("claude")\n',
      'AGENTS = {"claude": 1} | EXTRA\n',
      'AGENTS = ["claude"] + MORE\n',
      'AGENTS = {"claude": 1}\nAGENTS["codex"] = 2\n',
      'AGENTS = {"claude": 1}\nAGENTS |= {"codex": 2}\n',
      'AGENTS = {"claude": 1}\nAGENTS.update(codex=2)\n',
    ];
    for (const assigned of assignments) {
      expect(() => installerOptions(`${assigned}parser.add_argument("--agent", choices=AGENTS, help="claude, codex.")\n`), assigned).toThrow(/\(choices=AGENTS\), which the website can't read/);
    }
  });

  test('refuse nargs on an option, which --help shows in a way the site does not, and arguments it cannot see', () => {
    expect(() => installerOptions('parser.add_argument("--into", nargs="?", metavar="FOLDER", help="A folder.")\n')).toThrow(
      /the website shows one value after --into, and its nargs="\?" makes --help show it another way\. Remove nargs/,
    );
    for (const unpacked of ['**{"nargs": "+"}', '**EXTRA', '*MORE']) {
      expect(() => installerOptions(`parser.add_argument("--into", metavar="FOLDER", help="A folder.", ${unpacked})\n`), unpacked).toThrow(
        "install.py: the website can't read the arguments of --into that are unpacked with * or **. Write them out.",
      );
    }
  });

  test('refuse a call whose names it cannot read, rather than take it for a positional argument', () => {
    for (const names of ["'--force'", '*FORCE', 'f"--{name}"']) {
      expect(() => installerOptions(`x = 1\nparser.add_argument(${names}, ${SWITCH}, help="Force.")\n`), names).toThrow(
        /^install\.py line 2: the website can't read the names of this add_argument call\. Write them first, as double-quoted strings, such as "--force"\./,
      );
    }
  });

  test('refuse an option with no long flag, since the site shows each by its long flag', () => {
    expect(() => installerOptions(`parser.add_argument("-q", ${SWITCH}, help="Quiet.")\n`)).toThrow(/-q has no long flag/);
  });

  test('stop the build when an option the site describes is gone', () => {
    expect(() => installerOption('--gone')).toThrow(/no --gone option/);
  });
});
