import { readText } from './repo/files.ts';
import { getRepository } from './repo/index.ts';

/** One option of install.py, from its argparse definition: the flag, its value's name and its help text. */
export interface InstallerOption {
  readonly flag: string;
  /** The value's name in --help, such as FOLDER, or null for a switch or a choice. */
  readonly metavar: string | null;
  readonly help: string;
}

/** Adjacent Python string literals, joined: "a " "b" is "a b". f-strings are refused, since their text isn't known here. */
function joinedLiterals(text: string): string | null {
  const parts = [...text.matchAll(/(f?)"((?:[^"\\]|\\.)*)"/g)];
  if (parts.length === 0 || parts.some((p) => p[1] === 'f')) return null;
  return parts.map((p) => (p[2] ?? '').replace(/\\(["\\])/g, '$1')).join('');
}

/**
 * The installer's options, read from the parser.add_argument calls in install.py, so the site
 * describes each one in the installer's own --help words. Positional arguments are left out.
 */
export function installerOptions(source = readText(getRepository().root, 'install.py')): InstallerOption[] {
  const options: InstallerOption[] = [];
  for (const call of source.matchAll(/parser\.add_argument\(([\s\S]*?)\)\n/g)) {
    const body = call[1] ?? '';
    const flag = /^\s*"(--[a-z-]+)"/.exec(body)?.[1];
    if (flag === undefined) continue;
    const metavar = /\bmetavar="([^"]+)"/.exec(body)?.[1] ?? null;
    const helpAt = body.search(/\bhelp=/);
    const help = helpAt === -1 ? null : joinedLiterals(body.slice(helpAt + 'help='.length).replace(/,\s*$/, ''));
    if (help === null) throw new Error(`install.py: the website could not read the help text of ${flag}. Keep it a plain string.`);
    options.push({ flag, metavar, help });
  }
  if (options.length === 0) throw new Error('install.py: the website found no options in its parser.add_argument calls.');
  return options;
}

/** One option by its flag; throws if install.py no longer has it, so the page can't describe a missing option. */
export function installerOption(flag: string, options = installerOptions()): InstallerOption {
  const option = options.find((o) => o.flag === flag);
  if (option === undefined) throw new Error(`install.py has no ${flag} option, which the website describes.`);
  return option;
}
