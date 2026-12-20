import { createHash } from 'node:crypto';
import { readdirSync, readFileSync } from 'node:fs';
import path from 'node:path';

/**
 * A short fingerprint of everything in a skill's folder: SKILL.md, its references, scripts and
 * agent metadata. src/data/skills.yaml records, for each skill, the fingerprint its hand-written
 * summary was last checked against. When a skill changes, the build stops until someone rereads
 * the summary and records the new fingerprint with `npm run review:skills -- <name>`.
 *
 * Plain Node with no site imports, so scripts/review-skills.mjs can load it as it is.
 */
export function skillDigest(root: string, name: string): string {
  const folder = path.join(root, 'skills', name);
  const hash = createHash('sha256');
  for (const file of filesUnder(folder)) {
    // Line endings depend on the checkout, not on the skill.
    const text = readFileSync(path.join(folder, ...file.split('/')), 'utf8').replaceAll('\r\n', '\n');
    hash.update(`${file}\0${text}\0`);
  }
  return hash.digest('hex').slice(0, DIGEST_LENGTH);
}

export const DIGEST_LENGTH = 12;

/**
 * Files under a folder as sorted forward-slash paths. Leaves out what a checkout or a run can add
 * without changing the skill: dotfiles, such as .DS_Store, and Python's bytecode caches.
 */
function filesUnder(folder: string, prefix = ''): string[] {
  const files: string[] = [];
  for (const entry of readdirSync(folder, { withFileTypes: true })) {
    if (entry.name.startsWith('.') || entry.name === '__pycache__' || entry.name.endsWith('.pyc')) continue;
    const relative = prefix === '' ? entry.name : `${prefix}/${entry.name}`;
    if (entry.isDirectory()) files.push(...filesUnder(path.join(folder, entry.name), relative));
    else if (entry.isFile()) files.push(relative);
  }
  return files.sort();
}
