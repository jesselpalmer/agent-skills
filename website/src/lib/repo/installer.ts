/**
 * Reads install.py's REQUIRES map, which says which other skills each skill needs. The installer
 * is the source of truth for prerequisites, so the site never keeps its own copy.
 */
export type Requirements = ReadonlyMap<string, readonly string[]>;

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
 * What the site says about install.py itself: its length, the two lines that change the disk, and
 * that it makes no network requests and starts no other program. Those claims are checked here
 * against the source, so a change to the installer that breaks one stops the build instead of
 * leaving the site wrong.
 */
export interface InstallerFacts {
  readonly lines: number;
  /** Line of the one call that creates folders. */
  readonly mkdirLine: number;
  /** Line of the one call that creates links. */
  readonly symlinkLine: number;
  /** Top-level modules it imports, in file order. */
  readonly imports: readonly string[];
  readonly problems: readonly string[];
}

/**
 * Calls that change the disk, by kind. Only one mkdir and one symlink are expected. os.open of
 * os.devnull, which install.py uses to silence a stream, writes nothing.
 */
const DISK_CALLS: readonly (readonly [kind: string, pattern: RegExp])[] = [
  ['mkdir', /\.mkdir\(|\bos\.makedirs\(/],
  ['symlink', /\.symlink_to\(|\bos\.symlink\(/],
  ['delete', /\.unlink\(|\bos\.remove\(|\.rmdir\(|\bshutil\./],
  ['rename', /\.rename\(|\bos\.replace\(/],
  ['file write', /\.write_text\(|\.write_bytes\(|\.touch\(|\bopen\([^)]*["'][^"']*[wax+][^"']*["']/],
  ['permission change', /\bchmod\(|\bchown\(/],
  ['other write', /\.hardlink_to\(|\bos\.link\(|\btempfile\b|\bos\.open\((?!os\.devnull)/],
];
const OTHER_PROGRAMS = /\bsubprocess\b|\bos\.(?:system|popen|exec\w*|spawn\w*|posix_spawn\w*)\b|\bpty\b/;
const NETWORK_MODULES = new Set(['socket', 'ssl', 'http', 'urllib', 'ftplib', 'smtplib', 'poplib', 'imaplib', 'xmlrpc', 'asyncio', 'requests', 'httpx', 'aiohttp']);

export function installerFacts(source: string, file = 'install.py'): InstallerFacts {
  const problems: string[] = [];
  const lines = source.split('\n');
  const found = new Map<string, number[]>();
  const imports: string[] = [];
  lines.forEach((line, index) => {
    if (/^\s*#/.test(line)) return;
    for (const [kind, pattern] of DISK_CALLS) {
      if (pattern.test(line)) found.set(kind, [...(found.get(kind) ?? []), index + 1]);
    }
    if (OTHER_PROGRAMS.test(line)) {
      problems.push(`${file}:${index + 1} may start another program. The site says the installer starts no other program.`);
    }
    const imported = /^(?:import|from)\s+([A-Za-z_][\w]*)/.exec(line)?.[1];
    if (imported !== undefined) {
      imports.push(imported);
      if (NETWORK_MODULES.has(imported)) {
        problems.push(`${file}:${index + 1} imports ${imported}. The site says the installer makes no network requests.`);
      }
    }
  });
  const only = (kind: string): number => {
    const at = found.get(kind) ?? [];
    if (at.length !== 1) {
      problems.push(`${file} has ${at.length} ${kind} calls (lines ${at.join(', ') || 'none'}). The site names exactly one.`);
    }
    return at[0] ?? 0;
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
