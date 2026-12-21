#!/usr/bin/env node
// Records that a skill's entry in src/data/skills.yaml has been checked against the skill as it is
// now, by writing the skill folder's current fingerprint into the entry's `reviewed` field. Run it
// after rereading the entry, when a build stops with "skills/<name> has changed since this entry
// was checked against it".
//
//   node scripts/review-skills.mjs ci deliver   record ci and deliver
//   node scripts/review-skills.mjs --all        record every skill
//
// Options for tests: --root <folder> (default: this repository), --data <file> (default:
// src/data/skills.yaml in this website).
import { existsSync, readFileSync, readdirSync, realpathSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';
import { skillDigest } from '../src/lib/repo/digest.ts';

const website = path.resolve(fileURLToPath(import.meta.url), '../..');

/** Skills are the folders in skills/ that hold a SKILL.md. */
function skillNames(root) {
  return readdirSync(path.join(root, 'skills'), { withFileTypes: true })
    .filter((entry) => entry.isDirectory() && existsSync(path.join(root, 'skills', entry.name, 'SKILL.md')))
    .map((entry) => entry.name)
    .sort();
}

/**
 * Set `reviewed` in one skill's entry, keeping the rest of the file as written, line endings
 * included. Entries sit under the top-level `skills:` key, two spaces in, with their fields four
 * spaces in. Returns the new text and the value it replaced, if any.
 */
export function setReviewed(text, name, digest) {
  const eol = text.includes('\r\n') ? '\r\n' : '\n';
  const lines = text.split(/\r?\n/);
  const skills = lines.indexOf('skills:');
  const start = skills === -1 ? -1 : lines.findIndex((line, i) => i > skills && line === `  ${name}:`);
  if (start === -1) throw new Error(`src/data/skills.yaml has no entry for ${name} under skills:. Write one first.`);
  let end = start + 1;
  while (end < lines.length && (lines[end].startsWith('    ') || lines[end].trim() === '')) end += 1;
  const field = `    reviewed: '${digest}'`;
  const at = lines.slice(start + 1, end).findIndex((line) => line.startsWith('    reviewed:'));
  if (at === -1) {
    lines.splice(start + 1, 0, field);
    return { text: lines.join(eol), before: undefined };
  }
  const before = /^ {4}reviewed: '?([^'\s]*)'?/.exec(lines[start + 1 + at])?.[1];
  lines[start + 1 + at] = field;
  return { text: lines.join(eol), before };
}

function main() {
  const { values, positionals } = parseArgs({
    allowPositionals: true,
    options: { all: { type: 'boolean' }, root: { type: 'string' }, data: { type: 'string' } },
  });
  const root = path.resolve(values.root ?? path.join(website, '..'));
  const data = path.resolve(values.data ?? path.join(website, 'src', 'data', 'skills.yaml'));
  const known = skillNames(root);
  const names = values.all ? known : positionals;
  if (names.length === 0) {
    console.error('Name the skills whose entries you checked, or pass --all. For example: npm run review:skills -- ci');
    process.exit(2);
  }
  const unknown = names.filter((name) => !known.includes(name));
  if (unknown.length > 0) {
    console.error(`No skill named ${unknown.join(', ')}. Skills: ${known.join(', ')}.`);
    process.exit(2);
  }
  let text = readFileSync(data, 'utf8');
  for (const name of names) {
    const digest = skillDigest(root, name);
    const result = setReviewed(text, name, digest);
    text = result.text;
    if (result.before === digest) console.log(`skills.${name}.reviewed: ${digest}, unchanged`);
    else console.log(`skills.${name}.reviewed: ${result.before ?? 'none'} -> ${digest}`);
  }
  writeFileSync(data, text);
}

if (process.argv[1] && realpathSync(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    main();
  } catch (error) {
    console.error(error instanceof Error ? error.message : error);
    process.exit(1);
  }
}
