/**
 * Reads install.py's REQUIRES map, which says which other skills each skill needs. The installer
 * is the source of truth for prerequisites, so the site never keeps its own copy.
 */
export type Requirements = ReadonlyMap<string, readonly string[]>;

/**
 * install.py's text as the readers here take it, which must be as Python reads it: each \r\n,
 * which Git on Windows may write, made \n. Throws where Python would read it another way: at a \r
 * with no \n after it, which Python reads as a line end, so the readers here would take the code
 * after a comment for more of the comment; at a form feed, after which Python reads a line as not
 * indented; and at an encoding other than UTF-8 declared on its first two lines, in which other
 * bytes, even a line end, may stand for code.
 */
export function installerText(text: string): string {
  const source = text.replace(/\r\n/g, '\n');
  const lineAt = (at: number) => source.slice(0, at).split('\n').length;
  const odd = /[\r\f]/.exec(source);
  if (odd?.[0] === '\r') {
    throw new Error(`install.py line ${lineAt(odd.index)} has a carriage return with no newline after it, which Python reads as a line end and the website does not. End its lines with \\n.`);
  }
  // No advice: how to take a form feed out depends on where it is, in an indent, between words or in a string.
  if (odd?.[0] === '\f') throw new Error(`install.py line ${lineAt(odd.index)} has a form feed, which Python reads in ways the website does not.`);
  // Python reads the first declaration on line 1, or on line 2 when line 1 is blank or a comment,
  // and takes utf8, u8, utf, cp65001 and any name that starts utf-8-, such as utf-8-unix, for UTF-8.
  const [first = '', second = ''] = source.split('\n', 2);
  const declared = (line: string) => /^[ \t]*#.*?coding[:=][ \t]*([-\w.]+)/.exec(line)?.[1];
  const [encoding, line] = declared(first) !== undefined ? [declared(first), 1] : /^[ \t]*(?:#|$)/.test(first) ? [declared(second), 2] : [undefined, 0];
  const name = encoding?.toLowerCase().replace(/_/g, '-');
  if (encoding !== undefined && !['utf-8', 'utf8', 'u8', 'utf', 'cp65001'].includes(name ?? '') && !name?.startsWith('utf-8-')) {
    throw new Error(`install.py line ${line} declares the encoding ${encoding}, and the website reads install.py as UTF-8 only.`);
  }
  return source;
}

const BLOCK = /^REQUIRES\s*=\s*\{\n([\s\S]*?)\n\}/m;
const ENTRY = /"([a-z0-9-]+)"\s*:\s*\(([^)]*)\)/g;
const NAME = /"([a-z0-9-]+)"/g;

export function parseRequirements(source: string): Requirements {
  const block = BLOCK.exec(source)?.[1];
  if (block === undefined) {
    throw new Error('Could not find the REQUIRES map in install.py.');
  }
  const map = new Map<string, string[]>();
  for (const [, name, tuple] of block.matchAll(ENTRY)) {
    if (name === undefined || tuple === undefined) continue;
    if (map.has(name)) throw new Error(`install.py lists ${name} twice in REQUIRES.`);
    map.set(
      name,
      [...tuple.matchAll(NAME)].map((match) => match[1] ?? ''),
    );
  }
  // Every line that names a skill must have been read as an entry, so an unusual format fails here
  // rather than dropping a skill.
  const keys = [...block.matchAll(/^\s*"([a-z0-9-]+)"\s*:/gm)].map((match) => match[1]);
  if (keys.length !== map.size) {
    throw new Error('install.py REQUIRES has entries this parser could not read.');
  }
  for (const [name, needs] of map) {
    for (const required of needs) {
      if (!map.has(required)) throw new Error(`install.py REQUIRES: ${name} needs ${required}, which has no entry of its own.`);
    }
  }
  return map;
}

/**
 * Prerequisites first, each shared prerequisite once, then the skills themselves: the same order
 * as installation_order() in install.py.
 */
export function installationOrder(requires: Requirements, selected: readonly string[]): string[] {
  const ordered: string[] = [];
  const visiting = new Set<string>();
  const visit = (name: string) => {
    if (ordered.includes(name)) return;
    if (visiting.has(name)) throw new Error(`Circular skill dependency at ${name}`);
    const needs = requires.get(name);
    if (needs === undefined) throw new Error(`Unknown skill ${name}`);
    visiting.add(name);
    for (const required of needs) visit(required);
    visiting.delete(name);
    ordered.push(name);
  };
  for (const name of selected) visit(name);
  return ordered;
}

/** The other skills that installing this one also installs, in installation order. */
export function alsoInstalls(requires: Requirements, name: string): string[] {
  return installationOrder(requires, [name]).filter((other) => other !== name);
}

/**
 * What the site says about install.py itself: its length, the two lines that change the disk, the
 * modules it imports, and that it makes no network requests and starts no other program. Those
 * claims are checked here against the source, so a change to the installer that breaks one stops
 * the build instead of leaving the site wrong.
 */
export interface InstallerFacts {
  readonly lines: number;
  /** Line of the one call that creates folders, or null if there isn't exactly one (see problems). */
  readonly mkdirLine: number | null;
  /** Line of the one call that creates links, or null if there isn't exactly one (see problems). */
  readonly symlinkLine: number | null;
  /** Top-level modules it imports, each once, in file order. */
  readonly imports: readonly string[];
  readonly problems: readonly string[];
}

/**
 * The modules install.py may import. Each is in the standard library and was checked by hand: none
 * reaches the network, and the calls in them that write to disk or start a program are ones the
 * patterns below find. Importing anything else stops the build until someone checks the module and
 * adds it here.
 */
export const CHECKED_IMPORTS: ReadonlySet<string> = new Set([
  'argparse',
  'collections',
  'errno',
  'hashlib',
  'os',
  'pathlib',
  'pwd',
  're',
  'stat',
  'sys',
  'typing',
]);

/**
 * Calls that change the disk, by kind. Only one mkdir and one symlink are expected. os.open of
 * os.devnull, which install.py uses to silence a stream, writes nothing. Path.replace renames and
 * takes one argument, while str.replace takes two, so only a one-argument replace counts.
 */
const DISK_CALLS: readonly (readonly [kind: string, pattern: RegExp])[] = [
  ['mkdir', /\.mkdir\(|\bos\.makedirs\(/],
  ['symlink', /\.symlink_to\(|\bos\.symlink\(/],
  ['delete', /\.unlink\(|\bos\.remove\(|\.rmdir\(|\bshutil\./],
  ['rename', /\.rename\(|\bos\.replace\(|\.replace\((?:[^,()]|\([^()]*\))*\)/],
  ['file write', /\.write_text\(|\.write_bytes\(|\.touch\(|\bopen\([^)]*["'][^"']*[wax+][^"']*["']/],
  ['permission change', /\bchmod\(|\bchown\(/],
  ['other write', /\.hardlink_to\(|\bos\.link\(|\btempfile\b|\bos\.open\((?!os\.devnull)/],
];
const OTHER_PROGRAMS = /\bsubprocess\b|\bos\.(?:system|popen|exec\w*|spawn\w*|posix_spawn\w*|fork\w*)\b|\bpty\b/;
const RUNTIME_CODE = /\b__import__\(|\bimportlib\b|(?<![\w.])(?:exec|eval|compile)\(/;
const NETWORK_MODULES = new Set(['socket', 'ssl', 'http', 'urllib', 'ftplib', 'smtplib', 'poplib', 'imaplib', 'xmlrpc', 'asyncio', 'requests', 'httpx', 'aiohttp']);
/** Modules the patterns above find by their name, so they can't be renamed or have names taken from them. */
const FOUND_BY_NAME = new Set(['os', 'shutil', 'subprocess', 'pty', 'tempfile']);

/** One import statement: the module as written, and the name it is bound to if `as` renames it. */
interface Imported {
  readonly module: string;
  readonly alias: string | undefined;
  /** True for `from module import names`. */
  readonly names: boolean;
}

/**
 * One line of Python as far as the line alone shows it: its code, with what is inside its strings
 * left out and their quotes kept, and whether a comment ends it. A string opens at ', ", ''' or
 * """ and closes at the same quotes with no backslash before them. Strings that span lines are left
 * to the parse in the unit tests.
 */
function readLine(line: string): { readonly code: string; readonly comment: boolean } {
  let code = '';
  let quote: string | undefined;
  for (let i = 0; i < line.length; i += 1) {
    const char = line[i] ?? '';
    if (quote !== undefined) {
      if (char === '\\') i += 1;
      else if (line.startsWith(quote, i)) {
        code += quote;
        i += quote.length - 1;
        quote = undefined;
      }
      continue;
    }
    if (char === '#') return { code, comment: true };
    if (char === '"' || char === "'") {
      quote = line.startsWith(char.repeat(3), i) ? char.repeat(3) : char;
      code += quote;
      i += quote.length - 1;
      continue;
    }
    code += char;
  }
  return { code, comment: false };
}

/** The line with its comment removed and the text of its strings blanked (readLine), so a # or ; inside quotes can't hide code or pass for it. */
const codeOf = (line: string) => readLine(line).code;

/**
 * The imports on one logical line, wherever they sit: indented in a function, after a semicolon,
 * or several modules after one import.
 */
function importsOn(line: string): Imported[] {
  const found: Imported[] = [];
  for (const statement of codeOf(line).split(';')) {
    const plain = /^\s*import\s+(.+)$/.exec(statement)?.[1];
    if (plain !== undefined) {
      for (const part of plain.split(',')) {
        const [, module, alias] = /^\s*([\w.]+)(?:\s+as\s+(\w+))?\s*$/.exec(part) ?? [];
        found.push({ module: module ?? part.trim(), alias, names: false });
      }
      continue;
    }
    const from = /^\s*from\s+(\.*[\w.]*)\s+import\b/.exec(statement)?.[1];
    if (from !== undefined) found.push({ module: from, alias: undefined, names: true });
  }
  return found;
}

/**
 * Whether a line goes on to the next, as Python reads it: it ends in a backslash outside any
 * comment (readLine), in code or in a string. A comment ends at its line, whatever its last character.
 */
const continues = (line: string) => line.endsWith('\\') && !readLine(line).comment;

/** Lines that go on to the next (continues) joined to it, each logical line with its first line number. */
function logicalLines(lines: readonly string[]): { text: string; at: number }[] {
  const joined: { text: string; at: number }[] = [];
  let pending: { text: string; at: number } | undefined;
  lines.forEach((line, index) => {
    const text = pending === undefined ? line : `${pending.text} ${line.trimStart()}`;
    const at = pending?.at ?? index + 1;
    if (continues(text)) {
      pending = { text: text.slice(0, -1), at };
    } else {
      pending = undefined;
      joined.push({ text, at });
    }
  });
  if (pending !== undefined) joined.push(pending);
  return joined;
}

export function installerFacts(source: string, file = 'install.py'): InstallerFacts {
  const problems: string[] = [];
  const lines = source.split('\n');
  const found = new Map<string, number[]>();
  const imports: string[] = [];
  for (const { text: line, at } of logicalLines(lines)) {
    if (/^\s*#/.test(line)) continue;
    for (const [kind, pattern] of DISK_CALLS) {
      if (pattern.test(line)) found.set(kind, [...(found.get(kind) ?? []), at]);
    }
    if (OTHER_PROGRAMS.test(line)) {
      problems.push(`${file}:${at} may start another program. The site says the installer starts no other program.`);
    }
    if (RUNTIME_CODE.test(codeOf(line))) {
      problems.push(`${file}:${at} loads a module or runs code by name at run time, which the site's checks can't follow.`);
    }
    for (const { module, alias, names } of importsOn(line)) {
      const top = module.split('.')[0] ?? module;
      if (top === '' || !/^\w+$/.test(top)) {
        problems.push(`${file}:${at} has an import this check can't read: ${module}.`);
        continue;
      }
      if (!imports.includes(top)) imports.push(top);
      if (NETWORK_MODULES.has(top)) {
        problems.push(`${file}:${at} imports ${top}. The site says the installer makes no network requests.`);
      } else if (!CHECKED_IMPORTS.has(top)) {
        problems.push(
          `${file}:${at} imports ${top}, which the site's checks don't cover. Check that it reaches no network, ` +
            'starts no program and writes nothing, then add it to CHECKED_IMPORTS in website/src/lib/repo/installer.ts.',
        );
      }
      if (FOUND_BY_NAME.has(top) && (alias !== undefined || names)) {
        problems.push(
          `${file}:${at} imports ${names ? `names from ${top}` : `${top} as ${alias}`}. The checks for disk ` +
            `changes and other programs look for "${top}.", so write ${top}.<name> instead.`,
        );
      }
    }
  }
  const only = (kind: string): number | null => {
    const at = found.get(kind) ?? [];
    if (at.length !== 1) {
      problems.push(`${file} has ${at.length} ${kind} calls (lines ${at.join(', ') || 'none'}). The site names exactly one.`);
    }
    return at.length === 1 ? (at[0] ?? null) : null;
  };
  const mkdirLine = only('mkdir');
  const symlinkLine = only('symlink');
  for (const [kind, at] of found) {
    if (kind === 'mkdir' || kind === 'symlink') continue;
    problems.push(
      `${file} has a ${kind} on line ${at.join(', ')}. The site says the installer only creates folders and links; ` +
        'check that claim, then update website/src/lib/repo/installer.ts.',
    );
  }
  return {
    lines: lines.length - (source.endsWith('\n') ? 1 : 0),
    mkdirLine,
    symlinkLine,
    imports,
    problems,
  };
}
