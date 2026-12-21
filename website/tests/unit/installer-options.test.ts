import { describe, expect, test } from 'vitest';
import { installerOption, installerOptions } from '../../src/lib/installer-options.ts';

describe("the installer's options", () => {
  test('are read from install.py with their help text', () => {
    const options = installerOptions();
    expect(options.map((o) => o.flag)).toEqual(['--agent', '--into', '--no-detect', '--dry-run']);
    expect(installerOption('--dry-run', options)).toEqual({ flag: '--dry-run', metavar: null, help: 'Check and preview without writing.' });
    expect(installerOption('--into', options).metavar).toBe('FOLDER');
    expect(installerOption('--agent', options).help).toMatch(/^Also link into this agent's skills folder even if it was not detected: claude \(~\/\.claude\/skills\), .+ Repeatable\.$/);
  });

  test('join adjacent string literals and refuse text they cannot know', () => {
    const source = [
      'parser.add_argument(',
      '    "--x",',
      '    help="One "',
      '    "two.",',
      ')',
      'parser.add_argument("--y", help=f"Choose from {names}.")',
      '',
    ].join('\n');
    expect(() => installerOptions(source)).toThrow(/help text of --y/);
    expect(installerOptions(source.split('\n').slice(0, 5).join('\n') + '\n')).toEqual([{ flag: '--x', metavar: null, help: 'One two.' }]);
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
    const built = ['parser.add_argument("--x", help="Install " + NAME + " now.")', 'parser.add_argument("--y", help="Default " "%(default)s.")', 'parser.add_argument("--z", help="Into " % DIR)'];
    for (const line of built) expect(() => installerOptions(`${line}\n`), line).toThrow(/could not read the help text .*Keep it a plain string/);
    expect(installerOptions('parser.add_argument("--w", help="100%% local.", metavar="W")\n')).toEqual([{ flag: '--w', metavar: 'W', help: '100% local.' }]);
  });

  test('read \" and \\ in help text, and refuse any other escape, which only Python could read', () => {
    expect(installerOptions('parser.add_argument("--q", help="Say \\"hi\\" or \\\\.")\n')).toEqual([{ flag: '--q', metavar: null, help: 'Say "hi" or \\.' }]);
    expect(() => installerOptions('parser.add_argument("--n", help="Two\\nlines.")\n')).toThrow(/could not read the help text of --n \(help="Two\\nlines\."\)\. Keep it a plain string/);
  });

  test('end a call at its line even with a comment after it, so the next call is read on its own', () => {
    const source = ['parser.add_argument("--a", help="First.")  # the first', 'parser.add_argument("--b", help="Second.")', ''].join('\n');
    expect(installerOptions(source)).toEqual([
      { flag: '--a', metavar: null, help: 'First.' },
      { flag: '--b', metavar: null, help: 'Second.' },
    ]);
  });

  test('refuse an option with no help text, and read help written with spaces around =', () => {
    expect(() => installerOptions('parser.add_argument("--s", action="store_true")\n')).toThrow(/--s has no help text/);
    expect(installerOptions('parser.add_argument("--t", help = "Spaced.")\n')).toEqual([{ flag: '--t', metavar: null, help: 'Spaced.' }]);
  });

  test('read a metavar as they read help, and only a keyword argument, never text inside a string', () => {
    expect(installerOptions('parser.add_argument("--u", metavar = "FOLDER", help="Into.")\n')).toEqual([{ flag: '--u', metavar: 'FOLDER', help: 'Into.' }]);
    expect(() => installerOptions('parser.add_argument("--v", nargs=2, metavar=("A", "B"), help="Two.")\n')).toThrow(/could not read the metavar of --v \(metavar=\("A", "B"\), help="Two\."\)\. Keep it a plain string/);
    expect(installerOptions('parser.add_argument("--w", default="--help=no", help="Real.")\n')).toEqual([{ flag: '--w', metavar: null, help: 'Real.' }]);
  });

  test('refuse an option with no long flag, since the site shows each by its long flag', () => {
    expect(() => installerOptions('parser.add_argument("-q", help="Quiet.")\n')).toThrow(/-q has no long flag/);
  });

  test('stop the build when an option the site describes is gone', () => {
    expect(() => installerOption('--gone')).toThrow(/no --gone option/);
  });
});
