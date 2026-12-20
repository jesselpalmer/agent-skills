#!/usr/bin/env node
// Copies the brand files the site serves from brand/ into public/: the favicons, app icons and web
// manifest from brand/favicon/ (served from the site root, as brand/favicon/head.html expects),
// and the link-preview image. brand/ is the source; never edit the copies.
//
//   node scripts/sync-brand.mjs          copy them
//   node scripts/sync-brand.mjs --check  fail if a copy is missing or differs from brand/
//
// Options for tests: --brand <folder> (default: brand/ in this repository), --public <folder>
// (default: public/ in this website). The unit tests run --check, so a brand update can't leave
// the site serving old icons.
import { copyFileSync, existsSync, mkdirSync, readFileSync, readdirSync, realpathSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const website = path.resolve(fileURLToPath(import.meta.url), '../..');

function option(name, fallback) {
  const at = process.argv.indexOf(name);
  return at === -1 ? fallback : path.resolve(process.argv[at + 1] ?? '');
}

/** [file in brand/, path served from the site root] */
export function brandFiles(brand) {
  const favicons = readdirSync(path.join(brand, 'favicon'))
    .filter((name) => name !== 'head.html')
    .sort()
    .map((name) => [path.join('favicon', name), name]);
  return [...favicons, [path.join('social', 'og-image.png'), path.join('social', 'og-image.png')]];
}

function same(a, b) {
  return existsSync(b) && readFileSync(a).equals(readFileSync(b));
}

function main() {
  const brand = option('--brand', path.resolve(website, '..', 'brand'));
  const pub = option('--public', path.join(website, 'public'));
  const files = brandFiles(brand);
  if (process.argv.includes('--check')) {
    const stale = files.filter(([from, to]) => !same(path.join(brand, from), path.join(pub, to)));
    for (const [from, to] of stale) console.error(`public/${to} is not a copy of brand/${from}.`);
    if (stale.length > 0) {
      console.error('Run npm run sync:brand to copy the brand files into public/.');
      process.exit(1);
    }
    console.log(`Brand files OK: ${files.length} copies match brand/.`);
    return;
  }
  for (const [from, to] of files) {
    mkdirSync(path.dirname(path.join(pub, to)), { recursive: true });
    copyFileSync(path.join(brand, from), path.join(pub, to));
  }
  console.log(`Copied ${files.length} brand files into public/.`);
}

if (process.argv[1] && realpathSync(process.argv[1]) === fileURLToPath(import.meta.url)) main();
