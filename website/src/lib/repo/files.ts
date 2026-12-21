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
    // A path through a file, such as README.md/x, names nothing either.
    if ((error as NodeJS.ErrnoException).code === 'ENOTDIR') return undefined;
    throw error;
  }
}

/**
 * Why the site may not read a path from the repository's root, or null when it may. It may read a
 * path that isBuiltFrom accepts (inputs.ts), unless a symbolic link on the way, the file's own or a
 * linked folder's, leads outside website/ and the inputs, or leads nowhere. A path that is simply
 * missing is not refused: whether a file exists is the caller's question.
 */
export function refusal(root: string, relative: string): string | null {
  if (!isBuiltFrom(relative)) return `${relative} ${OUTSIDE}. Add it to inputs.ts if the site needs it.`;
  const full = path.join(root, relative);
  if (!existsSync(full)) {
    // existsSync follows links, so a link to nothing looks missing. Say what it is instead.
    return entryAt(full)?.isSymbolicLink() === true ? `${relative} is a symbolic link to ${readlinkSync(full)}, which does not exist.` : null;
  }
  const target = path.relative(realpathSync(root), realpathSync(full)).split(path.sep).join('/');
  if (isBuiltFrom(target)) return null;
  return `${relative} is read through a symbolic link as ${target === '' ? "the repository's root" : target}, which ${OUTSIDE}.`;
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
  if (!existsSync(full)) throw new Error(`${where} is a symbolic link to ${readlinkSync(full)}, which does not exist.`);
  if (statSync(full).isDirectory()) throw new Error(`${where} links to a folder. Copy its files in instead.`);
}

/** Folder names directly inside a folder, sorted. A link to a folder or to nothing stops with an error, as in listFiles. */
export function listFolders(root: string, relative: string): string[] {
  const base = builtFrom(root, relative);
  const folders: string[] = [];
  for (const entry of readdirSync(base, { withFileTypes: true })) {
    if (entry.isDirectory()) folders.push(entry.name);
    else if (entry.isSymbolicLink()) refuseLinkedFolder(`${relative}/${entry.name}`, path.join(base, entry.name));
  }
  return folders.sort();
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
    for (const entry of readdirSync(folder, { withFileTypes: true })) {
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
