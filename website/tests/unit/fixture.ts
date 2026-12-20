import { cpSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';

/**
 * A throwaway copy of the repository files the consistency checks read (skills/, tests/,
 * README.md, install.py and LICENSE) plus the website's own data, laid out as <root>/ and
 * <root>/website/. Tests edit the copy to show that each consistency check fails when its source
 * changes.
 */
export interface Fixture {
  root: string;
  website: string;
  /** Change one file. Throws if the change does nothing, so a stale test can't pass vacuously. */
  edit(file: string, change: (text: string) => string): void;
  cleanup(): void;
}

export function fixture(): Fixture {
  const repository = path.resolve('..');
  const root = mkdtempSync(path.join(tmpdir(), 'codepail-site-'));
  for (const entry of ['skills', 'tests', 'README.md', 'install.py', 'LICENSE']) {
    cpSync(path.join(repository, entry), path.join(root, entry), { recursive: true });
  }
  cpSync(path.resolve('src', 'data'), path.join(root, 'website', 'src', 'data'), { recursive: true });
  return {
    root,
    website: path.join(root, 'website'),
    edit(file, change) {
      const full = path.join(root, file);
      const before = readFileSync(full, 'utf8');
      const after = change(before);
      if (after === before) throw new Error(`The test's edit to ${file} changed nothing. Has the file changed?`);
      writeFileSync(full, after);
    },
    cleanup() {
      rmSync(root, { recursive: true, force: true });
    },
  };
}

/** Replace text that must occur exactly once, so an edit can't silently hit the wrong place. */
export function replaceOnce(text: string, find: string, replacement: string): string {
  const count = text.split(find).length - 1;
  if (count !== 1) throw new Error(`Expected "${find}" once, found it ${count} times.`);
  return text.replace(find, replacement);
}
