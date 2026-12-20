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
