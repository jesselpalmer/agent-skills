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
type Keyword = 'help' | 'metavar' | 'action' | 'choices' | 'nargs';

const firstLine = (text: string) => text.split('\n')[0]?.trim() ?? '';

/** Text to match as it is written, in a regular expression. */
const literally = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/**
 * Python's string literals and comments, as patterns. A triple-quoted string ends at the first
 * three quotes that no backslash escapes, and a one-line string goes on past a backslash before a
 * newline, as Python reads them.
 */
const TRIPLE_DOUBLE = String.raw`"""((?:[^"\\]|\\[\s\S]|"(?!""))*)"""`;
const TRIPLE_SINGLE = String.raw`'''(?:[^'\\]|\\[\s\S]|'(?!''))*'''`;
const ONE_LINE_DOUBLE = String.raw`"((?:[^"\\\n]|\\[\s\S])*)"`;
const ONE_LINE_SINGLE = String.raw`'(?:[^'\\\n]|\\[\s\S])*'`;
const LITERAL_OR_COMMENT = new RegExp([TRIPLE_DOUBLE, TRIPLE_SINGLE, ONE_LINE_DOUBLE, ONE_LINE_SINGLE, String.raw`#[^\n]*`].join('|'), 'g');

/** A double-quoted string literal at the start of a text: its f, if any, and what it holds, triple-quoted or on one line. */
const LEADING_LITERAL = new RegExp(String.raw`^\s*(f?)(?:${TRIPLE_DOUBLE}|${ONE_LINE_DOUBLE})`);

/**
 * Python source with its comments blanked out, and with `strings`, the text inside every string
 * literal too, each character turned into a space and each newline kept, so what is left lines up
 * with the source: a pattern can then find code without matching inside a comment or a string.
 */
function blanked(source: string, { strings }: { readonly strings: boolean }): string {
  const spaces = (text: string) => text.replace(/[^\n]/g, ' ');
  return source.replace(LITERAL_OR_COMMENT, (found) => {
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

/** The position of the bracket that closes the one at `open`, in code with its strings and comments blanked, or -1. */
function closing(code: string, open: number): number {
  let depth = 0;
  for (let i = open; i < code.length; i++) {
    const char = code.charAt(i);
    if ('([{'.includes(char)) depth++;
    else if (')]}'.includes(char) && --depth === 0) return i;
  }
  return -1;
}

/**
 * An argument's value when it is only plain double-quoted Python string literals, joined as Python
 * joins adjacent ones: "a " "b" is "a b". Null when the text is not known here: it does not start
 * with such a literal, a literal is an f-string or has an escape other than \" and \\, or
 * something other than space follows, such as + NAME or % value. Pass it text with its comments
 * blanked out, as keywordArgument gives a value, so a comment between two literals doesn't end the
 * value.
 */
function leadingLiterals(text: string): string | null {
  const parts: string[] = [];
  let rest = text;
  for (let m = LEADING_LITERAL.exec(rest); m !== null; m = LEADING_LITERAL.exec(rest)) {
    if (m[1] === 'f') return null;
    let plain = true;
    parts.push(
      (m[2] ?? m[3] ?? '').replace(/\\([\s\S])/g, (_, char: string) => {
        // \n, \t, \u2019, a backslash before a newline and the rest would need Python's rules to read: refuse them.
        if (char !== '"' && char !== '\\') plain = false;
        return char;
      }),
    );
    if (!plain) return null;
    rest = rest.slice(m[0].length);
  }
  return parts.length === 0 || !/^\s*$/.test(rest) ? null : parts.join('');
}

/**
 * Help text as --help shows it (leadingLiterals). argparse fills in help text with %, so %% is a
 * percent sign, and any other % is null, since what argparse would put there is not known here.
 */
function helpText(text: string): string | null {
  const written = leadingLiterals(text);
  if (written === null || written.replace(/%%/g, '').includes('%')) return null;
  return written.replace(/%%/g, '%');
}

/**
 * The items of a list, tuple, set or dict, from the text between its brackets, split at its own
 * commas: each item's text as written, and as code with its strings and the inside of its brackets
 * blanked (outermost), which lines up with it. An empty item, as after a trailing comma, is left out.
 */
function items(text: string, code: string): { readonly text: string; readonly code: string }[] {
  const top = outermost(code);
  const found: { text: string; code: string }[] = [];
  let from = 0;
  for (const end of [...top.matchAll(/,/g)].map((m) => m.index).concat(top.length)) {
    if (text.slice(from, end).trim() !== '') found.push({ text: text.slice(from, end).trim(), code: top.slice(from, end).trim() });
    from = end + 1;
  }
  return found;
}

/** Strings the website read, or why it could not read them, said so that it ends a sentence. */
type Strings = { readonly strings: readonly string[] } | { readonly problem: string };

/** The line of the source that a position in it is on, counted from 1. */
const lineAt = (source: string, at: number) => source.slice(0, at).split('\n').length;

/**
 * The strings a name holds when install.py gives it, in the one statement at its top level that
 * names it, NAME = and a dict, list, tuple or set of plain string literals and nothing more: a
 * dict's keys, such as "claude" in AGENTS = {"claude": Agent(...)}, or the others' items. A problem
 * when it holds none there, or when the text shows it given or changed another way, as by
 * AGENTS["x"] = ..., AGENTS |= ..., {...} | EXTRA, or with a type, as in AGENTS: dict[str, Agent].
 * A change made in an indented block, as in a function or a loop, is not seen here: the unit tests
 * compare the choices with install.py's own parser.
 */
function namedStrings(source: string, name: string): Strings {
  const commentless = blanked(source, { strings: false });
  const code = blanked(source, { strings: true });
  const statements = [...code.matchAll(new RegExp(String.raw`^${name}\b`, 'gm'))].map((m) => lineAt(source, m.index));
  if (statements.length === 0) return { problem: `install.py gives ${name} no value at its top level` };
  if (statements.length > 1) return { problem: `${name} is named by ${statements.length} statements at install.py's top level (lines ${statements.join(', ')}), so what it holds may change after it is given` };
  const only = new RegExp(String.raw`^${name}\s*=\s*[[({]`, 'm').exec(code);
  if (only === null) return { problem: `the one statement that names ${name}, on line ${statements.join('')}, is not ${name} = and a dict, list, tuple or set, which is all the website reads` };
  const open = only.index + only[0].length - 1;
  const close = closing(code, open);
  if (close === -1 || !/^[ \t]*(?:\n|$)/.test(code.slice(close + 1))) return { problem: `the value of ${name} goes on after its brackets (line ${lineAt(source, close === -1 ? open : close)})` };
  // Parentheses with something in them and no comma of their own make no tuple: () is an empty one.
  const inside = code.slice(open + 1, close);
  if (code.charAt(open) === '(' && inside.trim() !== '' && !outermost(inside).includes(',')) {
    const one = leadingLiterals(commentless.slice(open + 1, close));
    return { problem: one === null ? `${name} is given one value in parentheses, which the website does not read (line ${lineAt(source, open)})` : `${name} is given one string in parentheses, "${one}", which is no tuple. Add a comma after it` };
  }
  const strings: string[] = [];
  for (const item of items(commentless.slice(open + 1, close), code.slice(open + 1, close))) {
    // A dict's item is key: value, and its key ends at the item's first colon of its own.
    const colon = item.code.indexOf(':');
    const key = colon === -1 ? item.text : item.text.slice(0, colon).trim();
    const value = leadingLiterals(key);
    if (value === null) return { problem: `${name} holds ${firstLine(key)}, which is not a plain string in double quotes` };
    strings.push(value);
  }
  if (strings.length === 0) return { problem: `${name} holds no strings where install.py gives it (line ${lineAt(source, open)}), and the website does not read what is added later` };
  return { strings };
}

/**
 * An option's choices, from the value of its choices= argument: a list, tuple or set of plain
 * string literals and starred names (namedStrings), such as ("fast", "slow") or (*AGENTS, "all"),
 * or one such name alone, such as AGENTS. A problem when they are written any other way, such as
 * sorted(AGENTS) or a comprehension, which the website can't read.
 */
function choiceList(value: string, source: string): Strings {
  const text = value.trim();
  if (/^[A-Za-z_]\w*$/.test(text)) return namedStrings(source, text);
  const code = blanked(text, { strings: true });
  if (!/^[([{]/.test(text) || closing(code, 0) !== text.length - 1) return { problem: 'they are not a list, a tuple, a set or one name' };
  if (text.startsWith('(') && code.slice(1, -1).trim() !== '' && !outermost(code.slice(1, -1)).includes(',')) {
    const one = leadingLiterals(text.slice(1, -1));
    return { problem: one === null ? 'they are one value in parentheses, which the website does not read' : `they are one string in parentheses, "${one}", which is no tuple. Add a comma after it` };
  }
  const choices: string[] = [];
  for (const item of items(text.slice(1, -1), code.slice(1, -1))) {
    const literal = leadingLiterals(item.text);
    const starred = /^\*\s*([A-Za-z_]\w*)$/.exec(item.text)?.[1];
    if (literal !== null) {
      choices.push(literal);
      continue;
    }
    if (starred === undefined) return { problem: `${firstLine(item.text)} is neither a plain string in double quotes nor a starred name` };
    const named = namedStrings(source, starred);
    if ('problem' in named) return named;
    choices.push(...named.strings);
  }
  return choices.length > 0 ? { strings: choices } : { problem: 'there are none' };
}

/**
 * One add_argument call: the line of install.py it starts on, and the text between its
 * parentheses, two ways. Both have the length of the source's text, so a position in one is the
 * same position in the other.
 */
interface Call {
  readonly line: number;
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
  // keywordArgument finds a position in one view and reads the other there.
  if (commentless.length !== source.length || code.length !== source.length) throw new Error('installer-options.ts: blanked changed the length of install.py, so its views no longer line up.');
  const calls: Call[] = [];
  for (const start of code.matchAll(/\b\w+\.add_argument\(/g)) {
    const line = source.slice(0, start.index).split('\n').length;
    const open = start.index + start[0].length - 1;
    const close = closing(code, open);
    if (close === -1) throw new Error(`install.py line ${line}: the website found no ")" that closes this add_argument call. A string or a comment it could not read may hide it.`);
    calls.push({ line, commentless: commentless.slice(open + 1, close), outermost: outermost(code.slice(open + 1, close)) });
  }
  return calls;
}

/**
 * A keyword argument of a call, with its comments blanked out: `written`, the first line of the
 * whole argument from its name, for messages, and `value`, all the text after its =. It is looked
 * for among the call's own arguments alone, so help= inside a string, as in default="a, help=b", or
 * inside a nested call, as in type=make(help="b"), is not taken for it. Null when the call has no
 * such argument.
 */
function keywordArgument(call: Call, name: Keyword): { readonly written: string; readonly value: string } | null {
  const found = new RegExp(String.raw`(?:^|,)\s*(${name})\s*=\s*`, 'd').exec(call.outermost);
  const at = found?.indices?.[1]?.[0];
  if (found === null || at === undefined) return null;
  const from = found.index + found[0].length;
  const comma = call.outermost.indexOf(',', from);
  const end = comma === -1 ? call.outermost.length : comma;
  return { written: firstLine(call.commentless.slice(at, end)), value: call.commentless.slice(from, end) };
}

/**
 * Stops the build for an option the site would show with no metavar although it takes a value.
 * --help shows such a value as the flag's name in capitals, or as the list of its choices, and the
 * site shows neither. So an option that takes a value needs a metavar, unless it takes one of its
 * choices, every one of which the website can read (choiceList) and its help text names as a word.
 */
function checkNoMetavar(call: Call, flag: string, help: string, source: string): void {
  const action = keywordArgument(call, 'action');
  if (action !== null) {
    if (BOOLEAN_OPTIONAL.test(action.value)) return;
    const name = leadingLiterals(action.value);
    if (name === null) {
      throw new Error(`install.py: the website can't tell whether ${flag} takes a value from its action (${action.written}). It reads argparse's own actions written as strings, and BooleanOptionalAction.`);
    }
    if (SWITCH_ACTIONS.has(name)) return;
  }
  const choices = keywordArgument(call, 'choices');
  if (choices === null) throw new Error(`install.py: ${flag} takes a value but has no metavar, which the website shows after the flag. Add one, such as metavar="FOLDER".`);
  const list = choiceList(choices.value, source);
  if ('problem' in list) {
    throw new Error(
      `install.py: ${flag} takes one of its choices (${choices.written}), which the website can't read: ${list.problem}. ${flag} has no metavar. Add one, or write the choices as strings, or as a starred name such as *AGENTS for a dict or list of strings given once at the top of install.py, and name each one in the help text.`,
    );
  }
  const unnamed = list.strings.filter((choice) => !new RegExp(String.raw`(?<![\w-])${literally(choice)}(?![\w-])`).test(help));
  if (unnamed.length > 0) {
    throw new Error(`install.py: ${flag} takes one of its choices and has no metavar, so the website shows its help text alone, which must name each choice. It does not name ${unnamed.map((choice) => `"${choice}"`).join(', ')}.`);
  }
}

/**
 * The installer's options, read from the add_argument calls in install.py, so the site describes
 * each one in the installer's own --help words. Positional arguments are left out. An option is
 * shown by its long flag, so "-f", "--force" is --force.
 */
export function installerOptions(text = readText(getRepository().root, 'install.py')): InstallerOption[] {
  // Git on Windows may end lines with \r\n, which Python reads as \n.
  const source = text.replace(/\r\n/g, '\n');
  const options: InstallerOption[] = [];
  for (const call of addArgumentCalls(source)) {
    const names = [...(/^(?:\s*"[^"]*"\s*(?:,|$))*/.exec(call.commentless)?.[0] ?? '').matchAll(/"([^"]*)"/g)].map((m) => m[1] ?? '');
    const first = names[0];
    if (first === undefined) throw new Error(`install.py line ${call.line}: the website can't read the names of this add_argument call. Write them first, as double-quoted strings, such as "--force".`);
    // A name with no dash is a positional argument, such as "skills", which is no option.
    if (!first.startsWith('-')) continue;
    const flag = names.find((name) => /^--[a-z][a-z-]*$/.test(name));
    if (flag === undefined) throw new Error(`install.py: the option ${names.join(', ')} has no long flag, which is what the website shows.`);
    // Arguments unpacked from a list or a dict, such as **EXTRA, could hold anything, nargs and choices included.
    if (/(?:^|,)\s*\*/.test(call.outermost)) throw new Error(`install.py: the website can't read the arguments of ${flag} that are unpacked with * or **. Write them out.`);
    /** A keyword argument's plain string value, as read, null when the call has none; throws when it is written another way. */
    const plainArgument = (name: Keyword, what: string, read: (text: string) => string | null): string | null => {
      const argument = keywordArgument(call, name);
      if (argument === null) return null;
      const value = read(argument.value);
      if (value === null) throw new Error(`install.py: the website could not read the ${what} of ${flag} (${argument.written}). Keep it a plain string.`);
      return value;
    };
    const help = plainArgument('help', 'help text', helpText);
    if (help === null) throw new Error(`install.py: ${flag} has no help text, which the website shows beside it.`);
    // argparse shows a metavar as it is written: it fills in only help text with %.
    const metavar = plainArgument('metavar', 'metavar', leadingLiterals);
    const nargs = keywordArgument(call, 'nargs');
    if (nargs !== null) {
      throw new Error(`install.py: the website shows one value after ${flag}, and its ${nargs.written} makes --help show it another way. Remove nargs, or have src/lib/installer-options.ts show it.`);
    }
    if (metavar === null) checkNoMetavar(call, flag, help, source);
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
