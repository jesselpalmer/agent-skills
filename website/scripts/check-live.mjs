#!/usr/bin/env node
/**
 * Checks the site as visitors get it, after Vercel has deployed it: every page in the sitemap and
 * its Markdown copy, vercel.json's headers and redirects, the 404 page, and the skills index with
 * each archive's digest. The other tests run against a build served by serve.mjs, so only this one
 * would notice a deployment, a domain or a Vercel setting that does something else. It only reads
 * pages and runs no scripts, so no visit is counted.
 *
 * Usage: node scripts/check-live.mjs [--url https://codepail.dev]
 * With another address, such as a local serve.mjs, it leaves out the redirects from other domains.
 */
import { createHash } from 'node:crypto';
import { appendFileSync } from 'node:fs';
import { parseArgs } from 'node:util';
import { forHost, loadVercelConfig } from './vercel-config.mjs';

const SITE = 'https://codepail.dev';
const TIMEOUT_MS = 15_000;
const ATTEMPTS = 3;
const CONCURRENCY = 6;
const { values } = parseArgs({ options: { url: { type: 'string', default: SITE } } });
const origin = new URL(values.url).origin;
const host = new URL(SITE).host;
const config = loadVercelConfig();
const failures = [];
let checked = 0;

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/** A response with its body, read once. Busy servers and lost connections get another try. */
async function get(url) {
  let problem = '';
  for (let attempt = 1; attempt <= ATTEMPTS; attempt++) {
    try {
      const response = await fetch(url, {
        redirect: 'manual',
        signal: AbortSignal.timeout(TIMEOUT_MS),
        headers: { 'User-Agent': 'codepail-live-check (+https://codepail.dev)' },
      });
      const body = Buffer.from(await response.arrayBuffer());
      if (response.status !== 429 && response.status < 500) return { status: response.status, headers: response.headers, body };
      problem = `HTTP ${response.status}`;
    } catch (error) {
      problem = error instanceof Error ? `${error.message}${error.cause instanceof Error ? ` (${error.cause.message})` : ''}` : String(error);
    }
    if (attempt < ATTEMPTS) await sleep(attempt * 2000);
  }
  return { status: 0, headers: new Headers(), body: Buffer.alloc(0), problem };
}

/** Fetches a path, and checks its status and every header that vercel.json sets for it. */
async function expectPath(pathname, status = 200) {
  checked++;
  const response = await get(new URL(pathname, origin));
  if (response.status !== status) {
    failures.push(`${pathname}: ${response.problem ?? `HTTP ${response.status}`}, not ${status}`);
    return undefined;
  }
  const expected = new Map();
  for (const rule of config.headers) {
    if (forHost(rule, host) && rule.regex.test(pathname)) for (const { key, value } of rule.headers) expected.set(key, value);
  }
  for (const [key, value] of expected) {
    const got = response.headers.get(key);
    if (got !== value) failures.push(`${pathname}: ${key} is ${got === null ? 'missing' : `"${got}"`}, not "${value}"`);
  }
  if (!expected.has('X-Robots-Tag') && /noindex|none/.test(response.headers.get('x-robots-tag') ?? '')) {
    failures.push(`${pathname}: kept out of search by X-Robots-Tag`);
  }
  return response;
}

async function expectRedirect(from, to) {
  checked++;
  const response = await get(from);
  const location = response.headers.get('location');
  const target = location === null ? 'nowhere' : new URL(location, from).href;
  if (response.status !== 308 || target !== to) {
    failures.push(`${from}: ${response.problem ?? `HTTP ${response.status} to ${target}`}, not 308 to ${to}`);
  }
}

/** Runs the checks a few at a time. */
async function all(checks) {
  let next = 0;
  await Promise.all(
    Array.from({ length: CONCURRENCY }, async () => {
      while (next < checks.length) await checks[next++]();
    }),
  );
}

const sitemap = (await expectPath('/sitemap-0.xml'))?.body.toString('utf8') ?? '';
const locations = [...sitemap.matchAll(/<loc>([^<]+)<\/loc>/g)].map((match) => match[1]);
for (const location of locations) if (new URL(location).origin !== SITE) failures.push(`/sitemap-0.xml: lists ${location}, which is on another site`);
const pages = locations.map((location) => new URL(location).pathname);
if (!pages.includes('/')) failures.push('/sitemap-0.xml: does not list the home page');

const assets = new Set();
let commit;
const index = await expectPath('/.well-known/agent-skills/index.json');
let skills = [];
try {
  if (index !== undefined) skills = JSON.parse(index.body.toString('utf8')).skills;
  if (index !== undefined && skills.length === 0) failures.push('/.well-known/agent-skills/index.json: lists no skills');
} catch (error) {
  failures.push(`/.well-known/agent-skills/index.json: ${error.message}`);
}

await all([
  ...pages.map((page) => async () => {
    const html = (await expectPath(page))?.body.toString('utf8');
    if (html === undefined) return;
    const canonical = /<link rel="canonical" href="([^"]+)"/.exec(html)?.[1];
    if (canonical !== new URL(page, SITE).href) failures.push(`${page}: its canonical address is ${canonical}`);
    if (!html.trimEnd().endsWith('</html>')) failures.push(`${page}: is cut off, with no </html> at its end`);
    if (page === '/') commit = /\/commit\/([0-9a-f]{40})"/.exec(html)?.[1];
    for (const [, asset] of html.matchAll(/(?:src|href)="(\/_astro\/[^"]+)"/g)) assets.add(asset);
  }),
  ...pages.map((page) => async () => {
    const copy = page === '/' ? '/index.md' : `${page}.md`;
    const text = (await expectPath(copy))?.body.toString('utf8');
    if (text !== undefined && !text.startsWith('---\ntitle: ')) failures.push(`${copy}: does not start with its front matter`);
  }),
  ...skills.map((skill) => async () => {
    const pathname = new URL(skill.url, `${SITE}/.well-known/agent-skills/`).pathname;
    const archive = await expectPath(pathname);
    if (archive === undefined) return;
    const digest = `sha256:${createHash('sha256').update(archive.body).digest('hex')}`;
    if (digest !== skill.digest) failures.push(`${pathname}: its digest is ${digest}, and the index says ${skill.digest}`);
  }),
  () => expectPath('/llms.txt'),
  () => expectPath('/llms-full.txt'),
  () => expectPath('/robots.txt'),
  () => expectPath('/no-such-page', 404),
  () => expectRedirect(`${origin}/skills.html`, `${origin}/skills`),
  () => expectRedirect(`${origin}/skills/`, `${origin}/skills`),
  // The other domains keep the path and the query.
  ...(origin === SITE
    ? config.redirects.map((rule) => () => {
        const other = rule.has[0].value;
        return expectRedirect(`https://${other}/skills?from=check`, `${SITE}/skills?from=check`);
      })
    : []),
]);
if (assets.size === 0) failures.push('/: no page loads a script or style from /_astro/');
await all([...assets].map((asset) => () => expectPath(asset)));

const inCI = process.env.GITHUB_ACTIONS === 'true';
const shown = `built from ${commit ?? 'an unknown commit'}`;
if (inCI && process.env.GITHUB_STEP_SUMMARY) {
  const lines = [`### ${origin}: ${checked} addresses checked, ${failures.length} problems, ${shown}`, ...failures.map((failure) => `- ${failure}`)];
  appendFileSync(process.env.GITHUB_STEP_SUMMARY, `${lines.join('\n')}\n`);
}
if (failures.length > 0) {
  for (const failure of failures) if (inCI) console.error(`::error::${failure}`);
  console.error(`${failures.length} problem${failures.length === 1 ? '' : 's'} on ${origin}, ${shown}:\n${failures.map((failure) => `- ${failure}`).join('\n')}`);
  process.exit(1);
}
console.log(`Live site OK: ${checked} addresses on ${origin}, ${shown}.`);
