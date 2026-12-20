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

/** Every file below a folder, as paths relative to that folder, sorted. */
export function listFiles(root: string, relative: string): string[] {
  const base = path.join(root, relative);
  const found: string[] = [];
  const walk = (folder: string) => {
    for (const entry of readdirSync(folder, { withFileTypes: true })) {
      if (entry.name === '__pycache__' || entry.name === '.DS_Store') continue;
      const full = path.join(folder, entry.name);
      if (entry.isDirectory()) walk(full);
      else if (statSync(full).isFile()) found.push(path.relative(base, full).split(path.sep).join('/'));
    }
  };
  walk(base);
  return found.sort();
}
