#!/usr/bin/env node
/**
 * Checks the built site's links to other websites over the network. Links to files in this
 * repository are checked offline by check-links.mjs, so they are skipped here. CI runs this
 * weekly and on request, because outside sites can be slow or down for reasons unrelated to a change.
 *
 * Usage: node scripts/check-external-links.mjs [dist folder]
 */
import { readFileSync, readdirSync, statSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { fromHtml } from 'hast-util-from-html';
import { visit } from 'unist-util-visit';

const here = path.dirname(fileURLToPath(import.meta.url));
const dist = path.resolve(process.argv[2] ?? path.join(here, '..', 'dist'));
const ownRepository = /^https:\/\/github\.com\/jesselpalmer\/codepail\/(blob|tree)\//;
const TIMEOUT_MS = 15_000;
const ATTEMPTS = 3;
const CONCURRENCY = 6;

function walk(folder) {
  return readdirSync(folder).flatMap((name) => {
    const full = path.join(folder, name);
    return statSync(full).isDirectory() ? walk(full) : [full];
  });
}

const pagesByUrl = new Map();
for (const file of walk(dist).filter((f) => f.endsWith('.html'))) {
  visit(fromHtml(readFileSync(file, 'utf8')), 'element', (node) => {
    const href = node.tagName === 'a' ? node.properties.href : undefined;
    if (typeof href !== 'string' || !/^https?:\/\//.test(href)) return;
    if (href.startsWith('https://codepail.dev') || ownRepository.test(href)) return;
    const url = href.split('#')[0];
    if (!pagesByUrl.has(url)) pagesByUrl.set(url, new Set());
    pagesByUrl.get(url).add(path.relative(dist, file));
  });
}

async function check(url) {
  let last = '';
  for (let attempt = 1; attempt <= ATTEMPTS; attempt++) {
    try {
      const response = await fetch(url, {
        redirect: 'follow',
        signal: AbortSignal.timeout(TIMEOUT_MS),
        headers: { 'User-Agent': 'codepail-link-check (+https://codepail.dev)', Accept: 'text/html,*/*' },
      });
      await response.body?.cancel();
      if (response.ok) return { ok: true };
      // Rate limits and bot walls say nothing about whether the page exists.
      if (response.status === 429 || response.status === 403) return { ok: true, note: `HTTP ${response.status}` };
      last = `HTTP ${response.status}`;
      if (response.status < 500) break;
    } catch (error) {
      last = error instanceof Error ? error.message : String(error);
    }
    await new Promise((resolve) => setTimeout(resolve, attempt * 2000));
  }
  return { ok: false, note: last };
}

const urls = [...pagesByUrl.keys()].sort();
const failures = [];
const notes = [];
let next = 0;
await Promise.all(
  Array.from({ length: CONCURRENCY }, async () => {
    while (next < urls.length) {
      const url = urls[next++];
      const result = await check(url);
      const pages = [...pagesByUrl.get(url)].join(', ');
      if (!result.ok) failures.push(`${url} (${result.note}) on ${pages}`);
      else if (result.note) notes.push(`${url} (${result.note})`);
    }
  }),
);

for (const note of notes) console.warn(`Could not confirm, treated as working: ${note}`);
if (failures.length > 0) {
  console.error(`${failures.length} broken external link${failures.length === 1 ? '' : 's'}:\n${failures.map((f) => `- ${f}`).join('\n')}`);
  process.exit(1);
}
console.log(`External links OK: ${urls.length} URLs.`);
