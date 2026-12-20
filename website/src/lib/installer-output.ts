import { readFileSync } from 'node:fs';
import path from 'node:path';

/**
 * What install.py printed, saved by scripts/capture-installer.mjs: the command on the first line,
 * then its output. The unit tests run the installer again and compare, so these stay true.
 */
export interface InstallerRun {
  /** The command as typed, such as "python3 install.py --dry-run ci". */
  readonly command: string;
  readonly output: string;
}

export type InstallerRunName = 'dry-run-all' | 'dry-run-ci' | 'install-ci' | 'rerun-ci';

/** How the saved runs were made (scripts/capture-installer.mjs), for the note under each one shown. */
export const CAPTURE_NOTE =
  'Captured by running `install.py` from this commit in a new home folder, shown as `/home/you`, that already had a `~/.claude` folder, so Claude Code counts as detected. The output is complete and unedited. Your paths will differ.';

export function installerRun(name: InstallerRunName, websiteRoot = process.cwd()): InstallerRun {
  const file = path.join(websiteRoot, 'src', 'data', 'installer', `${name}.txt`);
  const [first = '', ...rest] = readFileSync(file, 'utf8').replace(/\n$/, '').split('\n');
  if (!first.startsWith('$ ') || rest.length === 0) {
    throw new Error(`${file} should start with "$ " and the command, then its output. Run npm run capture:installer.`);
  }
  return { command: first.slice(2), output: rest.join('\n') };
}
