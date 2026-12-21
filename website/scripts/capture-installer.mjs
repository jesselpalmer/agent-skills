#!/usr/bin/env node
// Records what install.py prints, for Fig. 2 on the home page and for Get started. It runs the
// installer from this checkout in a throwaway home folder that has a ~/.claude folder, so Claude
// Code counts as detected, and saves each run as src/data/installer/<name>.txt: the command on the
// first line, then the output, with paths shown as /home/you and /home/you/codepail.
//
//   node scripts/capture-installer.mjs          save what the installer prints now
//   node scripts/capture-installer.mjs --check  fail if it prints something other than the saved files
//
// Options for tests: --root <checkout> (default: this repository), --out <folder> (default:
// src/data/installer in this website). Set PYTHON to run the installer with another Python than
// python3. The site build reads only the saved files, so building needs no Python; the unit tests
// run --check, so a change to the installer's output can't go unnoticed.
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

/**
 * The runs, in order, in one home folder: the dry runs find nothing installed, the install starts
 * from what they left, which is nothing, and the rerun finds the links the install made.
 */
export const runs = [
  { name: 'dry-run-all', args: ['--dry-run'] },
  { name: 'dry-run-ci', args: ['--dry-run', 'ci'] },
  { name: 'install-ci', args: ['ci'] },
  { name: 'rerun-ci', args: ['ci'] },
];

export const shownHome = '/home/you';
export const shownCheckout = '/home/you/codepail';

const website = path.resolve(fileURLToPath(import.meta.url), '../..');

function option(name, fallback) {
  const at = process.argv.indexOf(name);
  return at === -1 ? fallback : path.resolve(process.argv[at + 1] ?? '');
}

/** Replace every spelling of a path, longest first, so a real path inside a temp path can't half-match. */
function hidePaths(text, replacements) {
  let result = text;
  for (const [from, to] of [...replacements].sort((a, b) => b[0].length - a[0].length)) result = result.split(from).join(to);
  return result;
}

/** Run the commands in order in one throwaway home folder and return what each printed, keyed by run name. */
export function capture(root) {
  const checkout = realpathSync(root);
  const home = mkdtempSync(path.join(tmpdir(), 'codepail-home-'));
  try {
    mkdirSync(path.join(home, '.claude'));
    const replacements = new Map([
      [checkout, shownCheckout],
      [root, shownCheckout],
      [realpathSync(home), shownHome],
      [home, shownHome],
    ]);
    const captured = {};
    for (const run of runs) {
      const result = spawnSync(process.env.PYTHON ?? 'python3', [path.join(checkout, 'install.py'), ...run.args], {
        cwd: checkout,
        encoding: 'utf8',
        env: { PATH: process.env.PATH ?? '', HOME: home, PYTHONDONTWRITEBYTECODE: '1', LANG: 'C.UTF-8' },
      });
      if (result.error) throw new Error(`Could not run python3 install.py ${run.args.join(' ')}: ${result.error.message}`);
      if (result.status !== 0 || result.stderr !== '') {
        throw new Error(`python3 install.py ${run.args.join(' ')} exited with ${result.status}:\n${result.stderr}${result.stdout}`);
      }
      captured[run.name] = hidePaths(`$ python3 install.py ${run.args.join(' ')}\n${result.stdout}`, replacements);
    }
    return captured;
  } finally {
    rmSync(home, { recursive: true, force: true });
  }
}

function main() {
  const root = option('--root', path.resolve(website, '..'));
  const out = option('--out', path.join(website, 'src', 'data', 'installer'));
  const captured = capture(root);
  if (process.argv.includes('--check')) {
    const stale = runs.filter(({ name }) => {
      const file = path.join(out, `${name}.txt`);
      return !existsSync(file) || readFileSync(file, 'utf8') !== captured[name];
    });
    for (const { name } of stale) {
      console.error(`${path.relative(process.cwd(), path.join(out, `${name}.txt`))} is not what install.py prints now, which is:\n${captured[name]}`);
    }
    if (stale.length > 0) {
      console.error('Run npm run capture:installer to save the new output, then check the pages that show it.');
      process.exit(1);
    }
    console.log(`Installer output OK: ${runs.length} runs match.`);
    return;
  }
  mkdirSync(out, { recursive: true });
  for (const run of runs) writeFileSync(path.join(out, `${run.name}.txt`), captured[run.name]);
  console.log(`Saved ${runs.length} runs to ${path.relative(process.cwd(), out)}.`);
}

if (process.argv[1] && realpathSync(process.argv[1]) === fileURLToPath(import.meta.url)) main();
