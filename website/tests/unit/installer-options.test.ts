import { describe, expect, test } from 'vitest';
import { installerOption, installerOptions } from '../../src/lib/installer-options.ts';

/** A switch, which takes no value, so the call needs no metavar. */
const SWITCH = 'action="store_true"';

describe("the installer's options", () => {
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
    expect(() => installerOptions(`x = 1\nparser.add_argument("--w", ${SWITCH}, help="Open."\n`)).toThrow(/^install\.py line 2: the website found no "\)" that closes this add_argument call\./);
  });

  test("read only the call's own arguments, not those of a call, a list or a tuple inside it", () => {
    expect(installerOptions(`parser.add_argument("--x", type=make(a, help="Fake.", metavar="NOPE"), ${SWITCH}, help="Real.")\n`)).toEqual([{ flag: '--x', metavar: null, help: 'Real.' }]);
    expect(installerOptions(`parser.add_argument("--y", default=["a", {"help": "Fake."}], ${SWITCH}, help="Real.")\n`)).toEqual([{ flag: '--y', metavar: null, help: 'Real.' }]);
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
  });

  test('or unless it takes one of its choices, written as strings that its help text names as words', () => {
    expect(installerOptions('parser.add_argument("--mode", choices=["fast", "slow"], help="Either fast or slow.")\n')).toEqual([{ flag: '--mode', metavar: null, help: 'Either fast or slow.' }]);
    expect(installerOptions('parser.add_argument("--agent", action="append", choices=(*AGENTS, "all"), help="An agent, or all of them.")\n')).toEqual([{ flag: '--agent', metavar: null, help: 'An agent, or all of them.' }]);
    expect(() => installerOptions('parser.add_argument("--mode", choices=["fast", "slow"], help="How to run.")\n')).toThrow(
      /--mode takes one of its choices and has no metavar, so the website shows its help text alone, which must name each choice\. It does not name "fast", "slow"\./,
    );
    // "all" inside "install" is no name for it.
    expect(() => installerOptions(`parser.add_argument("--a", choices=('all',), help="Install.")\n`)).toThrow(/It does not name "all"/);
    expect(() => installerOptions('parser.add_argument("--agent", choices=AGENTS, help="One agent.")\n')).toThrow(/--agent takes one of its choices \(choices=AGENTS\), which the website can't read, and has no metavar/);
  });

  test('refuse an option with no long flag, since the site shows each by its long flag', () => {
    expect(() => installerOptions(`parser.add_argument("-q", ${SWITCH}, help="Quiet.")\n`)).toThrow(/-q has no long flag/);
  });

  test('stop the build when an option the site describes is gone', () => {
    expect(() => installerOption('--gone')).toThrow(/no --gone option/);
  });
});
