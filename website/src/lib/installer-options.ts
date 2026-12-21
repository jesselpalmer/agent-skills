import { readText } from './repo/files.ts';
import { getRepository } from './repo/index.ts';

/** One option of install.py, from its argparse definition: the flag, its value's name and its help text. */
export interface InstallerOption {
  readonly flag: string;
  /**
   * The value's name in --help, such as FOLDER, or null when there is none: a switch takes no
   * value, and an option that takes one of its choices may leave it out, since its help text must
   * then name each choice (checkNoMetavar). An empty metavar is null too.
   */
  readonly metavar: string | null;
  readonly help: string;
}

/** Actions with which an option takes no value: argparse's switches, written as strings. */
const SWITCH_ACTIONS: ReadonlySet<string> = new Set(['store_true', 'store_false', 'store_const', 'append_const', 'count', 'help', 'version']);

/** argparse's action for a --flag and --no-flag pair, which is a class rather than a string: a switch too. */
const BOOLEAN_OPTIONAL = /^\s*(?:argparse\s*\.\s*)?BooleanOptionalAction\s*$/;

/** The keyword arguments of add_argument that the site reads. */
type Keyword = 'help' | 'metavar' | 'action' | 'choices';

const firstLine = (text: string) => text.split('\n')[0]?.trim() ?? '';

/** Text to match as it is written, in a regular expression. */
const literally = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/**
 * Python source with its comments blanked out, and with `strings`, the text inside every string
 * literal too, each character turned into a space and each newline kept, so what is left lines up
 * with the source: a pattern can then find code without matching inside a comment or a string. A
 * backslash before a newline goes on with a one-line string, as in Python.
 */
function blanked(source: string, { strings }: { readonly strings: boolean }): string {
  const literal = /"""[\s\S]*?"""|'''[\s\S]*?'''|"(?:[^"\\\n]|\\[\s\S])*"|'(?:[^'\\\n]|\\[\s\S])*'|#[^\n]*/g;
  const spaces = (text: string) => text.replace(/[^\n]/g, ' ');
  return source.replace(literal, (found) => {
    if (found.startsWith('#')) return spaces(found);
    if (!strings) return found;
    const quote = found.startsWith('"""') || found.startsWith("'''") ? found.slice(0, 3) : found.slice(0, 1);
    return `${quote}${spaces(found.slice(quote.length, -quote.length))}${quote}`;
  });
}

/**
 * Code with the inside of every bracket in it blanked, so what is left is the call's own arguments:
 * a keyword or a comma inside a nested call, a list or a tuple is none of them.
 */
function outermost(code: string): string {
  let depth = 0;
  let out = '';
  for (let i = 0; i < code.length; i++) {
    const char = code.charAt(i);
    if (')]}'.includes(char) && depth > 0) depth--;
    out += depth > 0 && char !== '\n' ? ' ' : char;
    if ('([{'.includes(char)) depth++;
  }
  return out;
}

/**
 * An argument's value when it is only plain double-quoted Python string literals, joined as Python
 * joins adjacent ones: "a " "b" is "a b". Null when the text is not known here: it does not start
 * with such a literal, a literal is an f-string or has an escape other than \" and \\, or
 * something other than space follows, such as + NAME or % value. argparse fills in help text with
 * %, so %% is a percent sign and any other % is null too. Pass it text with its comments blanked
 * out, as keywordArgument gives a value, so a comment between two literals doesn't end the value.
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
  if (parts.length === 0 || !/^\s*$/.test(rest)) return null;
  const joined = parts.join('');
  return joined.replace(/%%/g, '').includes('%') ? null : joined.replace(/%%/g, '%');
}

/**
 * One add_argument call: the text between its parentheses, two ways. Both have the length of the
 * source's text, so a position in one is the same position in the other.
 */
interface Call {
  /** With its comments blanked out, and its strings as written. */
  readonly commentless: string;
  /** With its comments, the text inside its strings and the inside of its brackets blanked out (outermost). */
  readonly outermost: string;
}

/**
 * The add_argument calls in Python source, each ending at the ")" that closes its "(", counted in
 * the code alone, so a parenthesis in a comment or a string doesn't end a call, and a call in a
 * comment is none.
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
    if (depth > 0) {
      const line = source.slice(0, start.index).split('\n').length;
      throw new Error(`install.py line ${line}: the website found no ")" that closes this add_argument call. A string or a comment it could not read may hide it.`);
    }
    calls.push({ commentless: commentless.slice(open, close - 1), outermost: outermost(code.slice(open, close - 1)) });
  }
  return calls;
}

/**
 * A keyword argument of a call, with its comments blanked out: `written`, the whole argument from
 * its name, for messages, and `value`, the text after its =. It is looked for among the call's own
 * arguments alone, so help= inside a string, as in default="a, help=b", or inside a nested call, as
 * in type=make(help="b"), is not taken for it. Null when the call has no such argument.
 */
function keywordArgument(call: Call, name: Keyword): { readonly written: string; readonly value: string } | null {
  const found = new RegExp(String.raw`(?:^|,)\s*(${name})\s*=\s*`, 'd').exec(call.outermost);
  const at = found?.indices?.[1]?.[0];
  if (found === null || at === undefined) return null;
  const from = found.index + found[0].length;
  const comma = call.outermost.indexOf(',', from);
  const end = comma === -1 ? call.outermost.length : comma;
  return { written: call.commentless.slice(at, end).trim(), value: call.commentless.slice(from, end) };
}

/**
 * Stops the build for an option the site would show with no metavar although it takes a value.
 * --help shows such a value as the flag's name in capitals, or as the list of its choices, and the
 * site shows neither. So an option that takes a value needs a metavar, unless it takes one of its
 * choices, written as strings, and its help text names each of them as a word.
 */
function checkNoMetavar(call: Call, flag: string, help: string): void {
  const action = keywordArgument(call, 'action');
  if (action !== null) {
    if (BOOLEAN_OPTIONAL.test(action.value)) return;
    const name = leadingLiterals(action.value);
    if (name === null) {
      throw new Error(`install.py: the website can't tell whether ${flag} takes a value from its action (${firstLine(action.written)}). It reads argparse's own actions written as strings, and BooleanOptionalAction.`);
    }
    if (SWITCH_ACTIONS.has(name)) return;
  }
  const choices = keywordArgument(call, 'choices');
  if (choices === null) throw new Error(`install.py: ${flag} takes a value but has no metavar, which the website shows after the flag. Add one, such as metavar="FOLDER".`);
  const written = [...choices.value.matchAll(/"((?:[^"\\\n]|\\.)*)"|'((?:[^'\\\n]|\\.)*)'/g)].map((m) => m[1] ?? m[2] ?? '');
  if (written.length === 0) {
    throw new Error(`install.py: ${flag} takes one of its choices (${firstLine(choices.written)}), which the website can't read, and has no metavar. Add one, or write the choices as strings that its help text names.`);
  }
  const unnamed = written.filter((choice) => !new RegExp(String.raw`(?<![\w-])${literally(choice)}(?![\w-])`).test(help));
  if (unnamed.length > 0) {
    throw new Error(`install.py: ${flag} takes one of its choices and has no metavar, so the website shows its help text alone, which must name each choice. It does not name ${unnamed.map((choice) => `"${choice}"`).join(', ')}.`);
  }
}

/**
 * The installer's options, read from the add_argument calls in install.py, so the site describes
 * each one in the installer's own --help words. Positional arguments are left out. An option is
 * shown by its long flag, so "-f", "--force" is --force.
 */
export function installerOptions(source = readText(getRepository().root, 'install.py')): InstallerOption[] {
  const options: InstallerOption[] = [];
  for (const call of addArgumentCalls(source)) {
    const names = [...(/^(?:\s*"[^"]*"\s*(?:,|$))*/.exec(call.commentless)?.[0] ?? '').matchAll(/"([^"]*)"/g)].map((m) => m[1] ?? '');
    if (!names[0]?.startsWith('-')) continue;
    const flag = names.find((name) => /^--[a-z][a-z-]*$/.test(name));
    if (flag === undefined) throw new Error(`install.py: the option ${names.join(', ')} has no long flag, which is what the website shows.`);
    /** A keyword argument's plain string value, null when the call has none; throws when it is written another way. */
    const plainArgument = (name: Keyword, what: string): string | null => {
      const argument = keywordArgument(call, name);
      if (argument === null) return null;
      const value = leadingLiterals(argument.value);
      if (value === null) throw new Error(`install.py: the website could not read the ${what} of ${flag} (${firstLine(argument.written)}). Keep it a plain string.`);
      return value;
    };
    const help = plainArgument('help', 'help text');
    if (help === null) throw new Error(`install.py: ${flag} has no help text, which the website shows beside it.`);
    const metavar = plainArgument('metavar', 'metavar');
    if (metavar === null) checkNoMetavar(call, flag, help);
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
