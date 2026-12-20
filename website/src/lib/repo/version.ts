/**
 * How many times the dev server has seen a file the site reads change. getRepository() keeps the
 * loaded repository until this moves; astro.config.ts's file watcher moves it. A global rather
 * than a module variable, because the config and the pages load separate copies of this module.
 */
const KEY = Symbol.for('codepail.repositoryVersion');
type WithVersion = typeof globalThis & { [KEY]?: number };

export function repositoryVersion(): number {
  return (globalThis as WithVersion)[KEY] ?? 0;
}

export function markRepositoryChanged(): void {
  const global = globalThis as WithVersion;
  global[KEY] = (global[KEY] ?? 0) + 1;
}
