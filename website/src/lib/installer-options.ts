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
 * An argument's value when it is only plain double-quoted Python string literals, joined as Python
 * joins adjacent ones: "a " "b" is "a b". Null when the text is not known here: it does not start
 * with such a literal, a literal is an f-string or has an escape other than \" and \\, or
 * something other than the next argument follows, such as + NAME or % value. argparse fills in
 * help text with %, so %% is a percent sign and any other % is null too.
 */
function leadingLiterals(text: string): string | null {
  const parts: string[] = [];
  let rest = text;
  for (let m = /^\s*(f?)"((?:[^"\\]|\\.)*)"/.exec(rest); m !== null; m = /^\s*(f?)"((?:[^"\\]|\\.)*)"/.exec(rest)) {
    if (m[1] === 'f') return null;
    let plain = true;
    parts.push(
      (m[2] ?? '').replace(/\\(.)/g, (_, char: string) => {
        // \n, \t, \u2019 and the rest would need Python's rules to read: refuse them.
        if (char !== '"' && char !== '\\') plain = false;
        return char;
      }),
    );
    if (!plain) return null;
    rest = rest.slice(m[0].length);
  }
  if (parts.length === 0 || !/^\s*(?:,|$)/.test(rest)) return null;
  const joined = parts.join('');
  return joined.replace(/%%/g, '').includes('%') ? null : joined.replace(/%%/g, '%');
}

/**
 * A keyword argument of a call, given the text between its parentheses: the text from the
 * argument's name on, for a message, and from its value on. The name must start an argument, after
 * the "(" or a comma, so help= inside an earlier string is not taken for it. Null when the call has
 * no such argument.
 */
function keywordArgument(body: string, name: string): { readonly written: string; readonly value: string } | null {
  const found = new RegExp(String.raw`(?:^|,)\s*${name}\s*=\s*`).exec(body);
  if (found === null) return null;
  return { written: body.slice(found.index + found[0].indexOf(name)), value: body.slice(found.index + found[0].length) };
}

/**
 * The installer's options, read from the add_argument calls in install.py, so the site describes
 * each one in the installer's own --help words. Positional arguments are left out. An option is
 * shown by its long flag, so "-f", "--force" is --force.
 */
export function installerOptions(source = readText(getRepository().root, 'install.py')): InstallerOption[] {
  const options: InstallerOption[] = [];
  // A call ends at the first ")" that ends its line, after which only a comment may follow.
  for (const call of source.matchAll(/\b\w+\.add_argument\(([\s\S]*?)\)[ \t]*(?:#[^\n]*)?\n/g)) {
    const body = call[1] ?? '';
    const names = [...(/^(?:\s*"[^"]*"\s*(?:,|$))*/.exec(body)?.[0] ?? '').matchAll(/"([^"]*)"/g)].map((m) => m[1] ?? '');
    if (!names[0]?.startsWith('-')) continue;
    const flag = names.find((name) => /^--[a-z][a-z-]*$/.test(name));
    if (flag === undefined) throw new Error(`install.py: the option ${names.join(', ')} has no long flag, which is what the website shows.`);
    const firstLine = (text: string) => text.split('\n')[0]?.trim() ?? '';
    const metavarArgument = keywordArgument(body, 'metavar');
    const metavar = metavarArgument === null ? null : leadingLiterals(metavarArgument.value);
    if (metavarArgument !== null && metavar === null) {
      throw new Error(`install.py: the website could not read the metavar of ${flag} (${firstLine(metavarArgument.written)}). Keep it a plain string.`);
    }
    const helpArgument = keywordArgument(body, 'help');
    if (helpArgument === null) throw new Error(`install.py: ${flag} has no help text, which the website shows beside it.`);
    const help = leadingLiterals(helpArgument.value);
    if (help === null) {
      throw new Error(`install.py: the website could not read the help text of ${flag} (${firstLine(helpArgument.written)}). Keep it a plain string.`);
    }
    options.push({ flag, metavar: metavar === '' ? null : metavar, help });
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
