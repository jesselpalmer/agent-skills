import { readText } from './repo/files.ts';
import { getRepository } from './repo/index.ts';

/** One option of install.py, from its argparse definition: the flag, its value's name and its help text. */
export interface InstallerOption {
  readonly flag: string;
  /**
   * The value's name in --help, such as FOLDER, or null for an option that takes no value (a
   * switch) or whose value is one of its choices, which the help text names. An empty metavar is
   * null too.
   */
  readonly metavar: string | null;
  readonly help: string;
}

/** Actions after which an option takes no value: argparse's switches. */
const SWITCH_ACTIONS = new Set(['store_true', 'store_false', 'store_const', 'append_const', 'count', 'help', 'version']);

/**
 * Python source with its comments blanked out, and with `strings`, the text inside every string
 * literal too, each character turned into a space and each newline kept, so what is left lines up
 * with the source: a pattern can then find code without matching inside a comment or a string.
 */
function blanked(source: string, { strings }: { readonly strings: boolean }): string {
  const literal = /"""[\s\S]*?"""|'''[\s\S]*?'''|"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*'|#[^\n]*/g;
  const spaces = (text: string) => text.replace(/[^\n]/g, ' ');
  return source.replace(literal, (found) => {
    if (found.startsWith('#')) return spaces(found);
    if (!strings) return found;
    const quote = found.startsWith('"""') || found.startsWith("'''") ? found.slice(0, 3) : found.slice(0, 1);
    return `${quote}${spaces(found.slice(quote.length, -quote.length))}${quote}`;
  });
}

/**
 * An argument's value when it is only plain double-quoted Python string literals, joined as Python
 * joins adjacent ones: "a " "b" is "a b". Null when the text is not known here: it does not start
 * with such a literal, a literal is an f-string or has an escape other than \" and \\, or
 * something other than the next argument follows, such as + NAME or % value. argparse fills in
 * help text with %, so %% is a percent sign and any other % is null too. Read it with the
 * comments blanked out, so one between two literals doesn't end the value.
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

/** One add_argument call: the text between its parentheses as written, and as `blanked` gives it. */
interface Call {
  readonly body: string;
  /** The body with its comments blanked out. */
  readonly commentless: string;
  /** The body with its comments and the text inside its strings blanked out. */
  readonly code: string;
}

/**
 * The add_argument calls in Python source, each ending at the ")" that closes its "(", counted in
 * the code alone, so a parenthesis in a comment or a string doesn't end a call.
 */
function addArgumentCalls(source: string): Call[] {
  const commentless = blanked(source, { strings: false });
  const code = blanked(source, { strings: true });
  const calls: Call[] = [];
  for (const start of code.matchAll(/\b\w+\.add_argument\(/g)) {
    const open = start.index + start[0].length;
    let depth = 1;
    let close = open;
    for (; close < code.length && depth > 0; close++) {
      if (code[close] === '(') depth++;
      else if (code[close] === ')') depth--;
    }
    if (depth > 0) throw new Error('install.py: an add_argument call has no closing ")". Is the file cut short?');
    calls.push({ body: source.slice(open, close - 1), commentless: commentless.slice(open, close - 1), code: code.slice(open, close - 1) });
  }
  return calls;
}

/**
 * A keyword argument of a call: `written`, the text from its name on, for messages, and `value`,
 * the text from its value on, with comments blanked out. The name must start an argument, after the
 * "(" or a comma and any comments, and it is looked for in the code alone, so help= inside a string,
 * as in default="a, help=b", is not taken for it. Null when the call has no such argument.
 */
function keywordArgument(call: Call, name: string): { readonly written: string; readonly value: string } | null {
  const found = new RegExp(String.raw`(?:^|,)\s*(${name})\s*=\s*`, 'd').exec(call.code);
  const at = found?.indices?.[1]?.[0];
  if (found === null || at === undefined) return null;
  return { written: call.body.slice(at), value: call.commentless.slice(found.index + found[0].length) };
}

/**
 * The installer's options, read from the add_argument calls in install.py, so the site describes
 * each one in the installer's own --help words. Positional arguments are left out. An option is
 * shown by its long flag, so "-f", "--force" is --force.
 */
export function installerOptions(source = readText(getRepository().root, 'install.py')): InstallerOption[] {
  const options: InstallerOption[] = [];
  const firstLine = (text: string) => text.split('\n')[0]?.trim() ?? '';
  for (const call of addArgumentCalls(source)) {
    const names = [...(/^(?:\s*"[^"]*"\s*(?:,|$))*/.exec(call.commentless)?.[0] ?? '').matchAll(/"([^"]*)"/g)].map((m) => m[1] ?? '');
    if (!names[0]?.startsWith('-')) continue;
    const flag = names.find((name) => /^--[a-z][a-z-]*$/.test(name));
    if (flag === undefined) throw new Error(`install.py: the option ${names.join(', ')} has no long flag, which is what the website shows.`);
    /** A keyword argument's plain string value, null when the call has none; throws when it is written another way. */
    const plainArgument = (name: string, what: string): string | null => {
      const argument = keywordArgument(call, name);
      if (argument === null) return null;
      const value = leadingLiterals(argument.value);
      if (value === null) throw new Error(`install.py: the website could not read the ${what} of ${flag} (${firstLine(argument.written)}). Keep it a plain string.`);
      return value;
    };
    const help = plainArgument('help', 'help text');
    if (help === null) throw new Error(`install.py: ${flag} has no help text, which the website shows beside it.`);
    const metavar = plainArgument('metavar', 'metavar');
    if (metavar === null) {
      // Without a metavar, --help shows the value as the flag's name in capitals, which the site
      // would leave out: so an option that takes a value needs one, unless it takes a choice.
      const action = plainArgument('action', 'action') ?? 'store';
      if (!SWITCH_ACTIONS.has(action) && keywordArgument(call, 'choices') === null) {
        throw new Error(`install.py: ${flag} takes a value but has no metavar, which the website shows after the flag. Add one, such as metavar="FOLDER".`);
      }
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
