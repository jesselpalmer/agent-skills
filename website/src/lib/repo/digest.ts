import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { listFiles } from './files.ts';

/**
 * A short fingerprint of everything in a skill's folder: SKILL.md, its references, scripts and
 * agent metadata, the same files the skill's page lists. src/data/skills.yaml records, for each
 * skill, the fingerprint its hand-written summary was last checked against. When a skill changes,
 * the build stops until someone rereads the summary and records the new fingerprint with
 * `npm run review:skills -- <name>`.
 *
 * Plain Node with no site imports, so scripts/review-skills.mjs can load it as it is.
 */
export function skillDigest(root: string, name: string): string {
  const folder = `skills/${name}`;
  const hash = createHash('sha256');
  for (const file of listFiles(root, folder)) {
    // Line endings depend on the checkout, not on the skill.
    const bytes = withUnixLineEndings(readFileSync(path.join(root, folder, ...file.split('/'))));
    hash.update(`${file}\0`);
    hash.update(bytes);
    hash.update('\0');
  }
  return hash.digest('hex').slice(0, DIGEST_LENGTH);
}

export const DIGEST_LENGTH = 12;

/** The bytes with every CR LF pair turned into LF, so any file, text or not, hashes the same on every checkout. */
function withUnixLineEndings(bytes: Buffer): Buffer {
  const out = Buffer.alloc(bytes.length);
  let length = 0;
  for (let i = 0; i < bytes.length; i += 1) {
    if (bytes[i] === 0x0d && bytes[i + 1] === 0x0a) continue;
    out[length] = bytes[i] ?? 0;
    length += 1;
  }
  return out.subarray(0, length);
}
