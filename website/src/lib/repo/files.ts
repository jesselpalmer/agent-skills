import { existsSync, lstatSync, readdirSync, readFileSync, readlinkSync, realpathSync, statSync } from 'node:fs';
import path from 'node:path';
import { isBuiltFrom } from './inputs.ts';

/**
 * The repository the site describes. Astro, Vitest and Playwright all run from website/, so the
 * repository is its parent. CODEPAIL_REPO_ROOT points the loaders at another checkout, which the
 * unit tests use for edited copies. The dev server's file watcher and scripts/check-links.mjs
 * don't read it.
 */
export function repoRoot(): string {
  const root = path.resolve(process.env['CODEPAIL_REPO_ROOT'] ?? path.join(process.cwd(), '..'));
  if (!existsSync(path.join(root, 'skills')) || !existsSync(path.join(root, 'install.py'))) {
    throw new Error(
      `Expected the Codepail repository at ${root}, with skills/ and install.py. ` +
        'Run the site from the website folder, or set CODEPAIL_REPO_ROOT.',
    );
  }
  return root;
}

const OUTSIDE = 'is outside website/ and the inputs in src/lib/repo/inputs.ts, so a change to it would not build the site again';

/** A path's own entry, not what a link there points to, or undefined when there is none. */
function entryAt(full: string) {
  try {
    return lstatSync(full, { throwIfNoEntry: false });
  } catch (error) {
    // A path through a file, such as README.md/x, or through a link that loops, names nothing either.
    const code = (error as NodeJS.ErrnoException).code;
    if (code === 'ENOTDIR' || code === 'ELOOP') return undefined;
    throw error;
  }
}

const slashed = (relative: string) => relative.split(path.sep).join('/');

/**
 * What a symbolic link that existsSync can't follow is, such as "a symbolic link to missing.md,
 * which does not exist", or null when the path is no link.
 */
function brokenLink(full: string): string | null {
  if (entryAt(full)?.isSymbolicLink() !== true) return null;
  const to = readlinkSync(full);
  try {
    statSync(full);
  } catch (error) {
    // Too many links to follow: a loop, here or further on, or a chain longer than the system allows.
    if ((error as NodeJS.ErrnoException).code === 'ELOOP') return `a symbolic link to ${to}, which ends in a loop of symbolic links`;
  }
  // The target may itself be a link that leads nowhere. It exists, so "does not exist" would be wrong.
  return `a symbolic link to ${to}, which ${entryAt(path.resolve(path.dirname(full), to)) === undefined ? 'does not exist' : 'leads nowhere'}`;
}

/**
 * The path from the repository's root that a path reaches once every symbolic link on the way is
 * followed, with a missing end kept as it is, in normal form, or what stops it: a link that leads
 * nowhere.
 */
function follow(root: string, relative: string): { readonly target: string } | { readonly broken: string } {
  const base = path.resolve(root);
  const full = path.join(base, relative);
  // existsSync follows links, so the deepest part that exists is reached through any links on the way.
  let existing = full;
  while (existing !== base && !existsSync(existing)) existing = path.dirname(existing);
  if (!existsSync(existing)) return { target: slashed(path.relative(base, full)) };
  const rest = path.relative(existing, full);
  if (rest !== '') {
    // The first part that does not exist is either missing, which the caller finds, or a link that leads nowhere.
    const next = path.join(existing, rest.split(path.sep)[0] ?? '');
    const broken = brokenLink(next);
    if (broken !== null) return { broken: next === full ? `${relative} is ${broken}.` : `${relative} is in ${slashed(path.relative(base, next))}, ${broken}.` };
  }
  return { target: slashed(path.relative(realpathSync(base), path.join(realpathSync(existing), rest))) };
}

/** refusal and realPath in one walk: where a path leads once its links are followed, or why the site may not read it. */
function reach(root: string, relative: string): { readonly target: string } | { readonly refused: string } {
  if (relative.includes('\0')) return { refused: `${JSON.stringify(relative)} has a NUL character, which no path can have.` };
  if (!isBuiltFrom(relative)) return { refused: `${relative} ${OUTSIDE}. Add it to inputs.ts if the site needs it.` };
  const reached = follow(root, relative);
  if ('broken' in reached) return { refused: reached.broken };
  if (isBuiltFrom(reached.target)) return reached;
  return { refused: `${relative} is read through a symbolic link as ${reached.target === '' ? "the repository's root" : reached.target}, which ${OUTSIDE}.` };
}

/**
 * Why the site may not read a path from the repository's root, or null when it may. It may read a
 * path that isBuiltFrom accepts (inputs.ts) and that has no NUL character, unless following the
 * symbolic links on the way, the file's own or a folder's, ends outside website/ and the inputs,
 * or at a link that leads nowhere. A path that is simply missing is not refused: whether a file
 * exists is the caller's question.
 */
export function refusal(root: string, relative: string): string | null {
  const reached = reach(root, relative);
  return 'refused' in reached ? reached.refused : null;
}

/**
 * The path from the repository's root that a path reads once every symbolic link on the way is
 * followed: skills/x/LICENSE linked to the root's LICENSE reads LICENSE. A path with no link on
 * the way reads itself, written in normal form. Throws the refusal for a path the site may not read.
 */
export function realPath(root: string, relative: string): string {
  const reached = reach(root, relative);
  if ('refused' in reached) throw new Error(reached.refused);
  return reached.target;
}

/** A path the site may read, joined to the root. Every reader below goes through this, and throws the refusal. */
function builtFrom(root: string, relative: string): string {
  const refused = refusal(root, relative);
  if (refused !== null) throw new Error(refused);
  return path.join(root, relative);
}

export function readText(root: string, relative: string): string {
  return readFileSync(builtFrom(root, relative), 'utf8');
}

/** A file's bytes, unchanged, for files the site serves as they are. */
export function readBytes(root: string, relative: string): Buffer {
  return readFileSync(builtFrom(root, relative));
}

/** Whether a path exists. Like every reader here, it throws for a path the site may not read (refusal). */
export function exists(root: string, relative: string): boolean {
  return existsSync(builtFrom(root, relative));
}

/** Whether a path is a file: false for a folder or a missing path. */
export function isFile(root: string, relative: string): boolean {
  const full = builtFrom(root, relative);
  return existsSync(full) && statSync(full).isFile();
}

/** Whether a file has an executable bit set, as the checkout has it. A link counts as the file it points to. */
export function isExecutable(root: string, relative: string): boolean {
  return (statSync(builtFrom(root, relative)).mode & 0o111) !== 0;
}

/**
 * Stops on a symbolic link found while listing a folder, unless it points to a file: a link to a
 * folder, because the installer links the whole skill folder, so what such a link holds would
 * depend on the machine, or a link to nothing.
 */
function refuseLinkedFolder(where: string, full: string): void {
  if (!existsSync(full)) throw new Error(`${where} is ${brokenLink(full) ?? 'missing'}.`);
  if (statSync(full).isDirectory()) throw new Error(`${where} links to a folder. Copy its files in instead.`);
}

/** A folder's entries in name order, so a listing stops at the same link on every machine. */
function entriesOf(folder: string) {
  return readdirSync(folder, { withFileTypes: true }).sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
}

/**
 * Folder names directly inside a folder, sorted, leftovers aside (isLeftover). A link to a folder
 * or to nothing stops with an error, as in listFiles.
 */
export function listFolders(root: string, relative: string): string[] {
  const base = builtFrom(root, relative);
  const folders: string[] = [];
  for (const entry of entriesOf(base)) {
    if (isLeftover(entry.name)) continue;
    if (entry.isDirectory()) folders.push(entry.name);
    else if (entry.isSymbolicLink()) refuseLinkedFolder(`${relative}/${entry.name}`, path.join(base, entry.name));
  }
  return folders;
}

/**
 * Names a checkout, an editor or a run can leave in a folder without changing what it holds:
 * dotfiles such as .DS_Store and swap files, Python's bytecode caches, editor backups, merge
 * leftovers and Windows thumbnails. Skill pages and skill fingerprints both leave them out.
 */
export function isLeftover(name: string): boolean {
  return name.startsWith('.') || name === '__pycache__' || name === 'Thumbs.db' || /(?:\.pyc|\.orig|\.rej|~)$/.test(name);
}

/**
 * Every file below a folder, as forward-slash paths relative to it, sorted, leftovers aside. A
 * link to a file counts as that file, which the readers above check like any other path. A link
 * to a folder or to nothing stops with an error.
 */
export function listFiles(root: string, relative: string): string[] {
  const base = builtFrom(root, relative);
  const found: string[] = [];
  const walk = (folder: string) => {
    for (const entry of entriesOf(folder)) {
      if (isLeftover(entry.name)) continue;
      const full = path.join(folder, entry.name);
      const where = path.relative(base, full).split(path.sep).join('/');
      if (entry.isDirectory()) walk(full);
      else if (entry.isSymbolicLink()) {
        refuseLinkedFolder(`${relative}/${where}`, full);
        found.push(where);
      } else if (entry.isFile()) found.push(where);
    }
  };
  walk(base);
  return found.sort();
}
