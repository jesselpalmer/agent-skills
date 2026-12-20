import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import path from 'node:path';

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

export function readText(root: string, relative: string): string {
  return readFileSync(path.join(root, relative), 'utf8');
}

/** A file's bytes, unchanged, for files the site serves as they are. */
export function readBytes(root: string, relative: string): Buffer {
  return readFileSync(path.join(root, relative));
}

export function exists(root: string, relative: string): boolean {
  return existsSync(path.join(root, relative));
}

/** Folder names directly inside a folder, sorted. */
export function listFolders(root: string, relative: string): string[] {
  return readdirSync(path.join(root, relative), { withFileTypes: true })
    .filter((entry) => entry.isDirectory())
    .map((entry) => entry.name)
    .sort();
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
 * link to a file counts as that file. A link to a folder stops with an error: the installer links
 * the whole skill folder, so what such a link holds depends on the machine.
 */
export function listFiles(root: string, relative: string): string[] {
  const base = path.join(root, relative);
  const found: string[] = [];
  const walk = (folder: string) => {
    for (const entry of readdirSync(folder, { withFileTypes: true })) {
      if (isLeftover(entry.name)) continue;
      const full = path.join(folder, entry.name);
      const where = path.relative(base, full).split(path.sep).join('/');
      if (entry.isDirectory()) walk(full);
      else if (statSync(full).isFile()) found.push(where);
      else if (statSync(full).isDirectory()) throw new Error(`${relative}/${where} links to a folder. Copy its files in instead.`);
    }
  };
  walk(base);
  return found.sort();
}
