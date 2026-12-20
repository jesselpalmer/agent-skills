#!/usr/bin/env node
/**
 * Checks the built site's links to other websites over the network. Links to files in this
 * repository on main are checked offline by check-links.mjs, so they are skipped here; every other
 * link, including other pages of this repository on GitHub, is fetched. CI runs this weekly and on
 * request, because outside sites can be slow or down for reasons unrelated to a change.
 *
 * Usage: node scripts/check-external-links.mjs [dist folder]
 */
import { appendFileSync, readFileSync, readdirSync, statSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { fromHtml } from 'hast-util-from-html';
import { visit } from 'unist-util-visit';
import { repositoryFileLink } from './repository-links.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const dist = path.resolve(process.argv[2] ?? path.join(here, '..', 'dist'));
const TIMEOUT_MS = 15_000;
const ATTEMPTS = 3;
const CONCURRENCY = 6;
const MAX_RETRY_AFTER_S = 60;
/**
 * Hosts that refuse automated requests with 403 whatever the page, such as sign-in walls. A 403
 * from any other host fails the check, because it can mean the page is gone or moved.
 */
const REFUSES_BOTS = new Set(['claude.ai', 'support.claude.com']);
const inCI = process.env.GITHUB_ACTIONS === 'true';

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
    if (href.startsWith('https://codepail.dev') || repositoryFileLink.test(href)) return;
    const url = href.split('#')[0];
    if (!pagesByUrl.has(url)) pagesByUrl.set(url, new Set());
    pagesByUrl.get(url).add(path.relative(dist, file));
  });
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/** Seconds to wait from a Retry-After header, which is either seconds or an HTTP date. */
function retryAfter(response) {
  const value = response.headers.get('retry-after');
  if (value === null) return null;
  const seconds = /^\d+$/.test(value) ? Number(value) : (Date.parse(value) - Date.now()) / 1000;
  return Number.isFinite(seconds) ? Math.min(Math.max(seconds, 0), MAX_RETRY_AFTER_S) : null;
}

async function check(url) {
  let last = '';
  for (let attempt = 1; attempt <= ATTEMPTS; attempt++) {
    let wait = attempt * 2;
    try {
      const response = await fetch(url, {
        redirect: 'follow',
        signal: AbortSignal.timeout(TIMEOUT_MS),
        headers: { 'User-Agent': 'codepail-link-check (+https://codepail.dev)', Accept: 'text/html,*/*' },
      });
      await response.body?.cancel();
      if (response.ok) return { ok: true };
      last = `HTTP ${response.status}`;
      if (response.status === 403 && REFUSES_BOTS.has(new URL(url).host)) return { ok: true, note: last };
      if (response.status === 429) wait = retryAfter(response) ?? wait * 5;
      else if (response.status < 500) break;
    } catch (error) {
      last = error instanceof Error ? error.message : String(error);
    }
    if (attempt < ATTEMPTS) await sleep(wait * 1000);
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
      else if (result.note) notes.push(`${url} (${result.note}, a host that refuses automated checks)`);
    }
  }),
);

// In GitHub Actions, warnings become annotations and the summary lists what wasn't confirmed.
for (const note of notes) console.warn(`${inCI ? '::warning::' : ''}Could not confirm, treated as working: ${note}`);
if (inCI && process.env.GITHUB_STEP_SUMMARY) {
  const lines = [
    `### External links: ${urls.length} checked, ${failures.length} broken, ${notes.length} unconfirmed`,
    ...failures.map((f) => `- Broken: ${f}`),
    ...notes.map((n) => `- Unconfirmed: ${n}`),
  ];
  appendFileSync(process.env.GITHUB_STEP_SUMMARY, `${lines.join('\n')}\n`);
}
if (failures.length > 0) {
  for (const failure of failures) if (inCI) console.error(`::error::Broken link: ${failure}`);
  console.error(`${failures.length} broken external link${failures.length === 1 ? '' : 's'}:\n${failures.map((f) => `- ${f}`).join('\n')}`);
  process.exit(1);
}
console.log(`External links OK: ${urls.length} URLs.`);
