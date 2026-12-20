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

  test('stop the build when an option the site describes is gone', () => {
    expect(() => installerOption('--gone')).toThrow(/no --gone option/);
  });
});
