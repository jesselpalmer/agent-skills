import { readText } from './repo/files.ts';
import { getRepository } from './repo/index.ts';

/** One option of install.py, from its argparse definition: the flag, its value's name and its help text. */
export interface InstallerOption {
  readonly flag: string;
  /** The value's name in --help, such as FOLDER, or null for a switch or a choice. */
  readonly metavar: string | null;
  readonly help: string;
}

/**
 * An argument's value when it is only Python string literals, joined as Python joins adjacent
 * ones: "a " "b" is "a b". Null when the text is not known here: it does not start with a literal,
 * a literal is an f-string, or something other than the next argument follows, such as + NAME or
 * % value. argparse fills in help text with %, so %% is a percent sign and any other % is null too.
 */
function leadingLiterals(text: string): string | null {
  const parts: string[] = [];
  let rest = text;
  for (let m = /^\s*(f?)"((?:[^"\\]|\\.)*)"/.exec(rest); m !== null; m = /^\s*(f?)"((?:[^"\\]|\\.)*)"/.exec(rest)) {
    if (m[1] === 'f') return null;
    parts.push((m[2] ?? '').replace(/\\(["\\])/g, '$1'));
    rest = rest.slice(m[0].length);
  }
  if (parts.length === 0 || !/^\s*(?:,|$)/.test(rest)) return null;
  const joined = parts.join('');
  return joined.replace(/%%/g, '').includes('%') ? null : joined.replace(/%%/g, '%');
}

/**
 * The installer's options, read from the add_argument calls in install.py, so the site describes
 * each one in the installer's own --help words. Positional arguments are left out. An option is
 * shown by its long flag, so "-f", "--force" is --force.
 */
export function installerOptions(source = readText(getRepository().root, 'install.py')): InstallerOption[] {
  const options: InstallerOption[] = [];
  for (const call of source.matchAll(/\b\w+\.add_argument\(([\s\S]*?)\)\n/g)) {
    const body = call[1] ?? '';
    const names = [...(/^(?:\s*"[^"]*"\s*(?:,|$))*/.exec(body)?.[0] ?? '').matchAll(/"([^"]*)"/g)].map((m) => m[1] ?? '');
    if (!names[0]?.startsWith('-')) continue;
    const flag = names.find((name) => /^--[a-z][a-z-]*$/.test(name));
    if (flag === undefined) throw new Error(`install.py: the option ${names.join(', ')} has no long flag, which is what the website shows.`);
    const metavar = /\bmetavar="([^"]+)"/.exec(body)?.[1] ?? null;
    const helpAt = body.search(/\bhelp=/);
    const help = helpAt === -1 ? null : leadingLiterals(body.slice(helpAt + 'help='.length));
    if (help === null) throw new Error(`install.py: the website could not read the help text of ${flag}. Keep it a plain string.`);
    options.push({ flag, metavar, help });
  }
  if (options.length === 0) throw new Error('install.py: the website found no options in its add_argument calls.');
  return options;
}

/** One option by its flag; throws if install.py no longer has it, so the page can't describe a missing option. */
export function installerOption(flag: string, options = installerOptions()): InstallerOption {
  const option = options.find((o) => o.flag === flag);
  if (option === undefined) throw new Error(`install.py has no ${flag} option, which the website describes.`);
  return option;
}
