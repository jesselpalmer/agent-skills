#!/usr/bin/env node
/**
 * Checks the built site without a network: every internal link and fragment, every link to a
 * file in this repository on GitHub (against the checkout, including heading anchors and line
 * numbers, and pinned to the commit the site describes), canonical and social URLs, the sitemap,
 * duplicate ids, and that no file names the repository's old name. Other external links are
 * checked separately in CI, because they need the network and can fail for reasons outside this
 * repository.
 *
 * Usage: node scripts/check-links.mjs [dist folder] [repository folder]
 * The commit is CODEPAIL_COMMIT, VERCEL_GIT_COMMIT_SHA or the repository's HEAD, as for the build.
 */
import { execFileSync } from 'node:child_process';
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import GithubSlugger from 'github-slugger';
import { fromHtml } from 'hast-util-from-html';
import { visit } from 'unist-util-visit';
import { repositoryFileLink } from './repository-links.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const website = path.resolve(here, '..');
const dist = path.resolve(process.argv[2] ?? path.join(website, 'dist'));
const repoRoot = path.resolve(process.argv[3] ?? path.join(website, '..'));
const site = new URL('https://codepail.dev');
// Built in two parts so this file does not itself contain the old name the repository test looks for.
const oldRepository = ['jesselpalmer', 'agent-skills'].join('/');

const errors = [];
const fail = (message) => errors.push(message);

function walk(folder) {
  return readdirSync(folder).flatMap((name) => {
    const full = path.join(folder, name);
    return statSync(full).isDirectory() ? walk(full) : [full];
  });
}

if (!existsSync(dist)) {
  console.error(`No build at ${dist}. Run npm run build first.`);
  process.exit(1);
}

const files = walk(dist);
const htmlFiles = files.filter((file) => file.endsWith('.html'));

/** The URL path a built file is served at, matching vercel.json's cleanUrls. */
function urlPath(file) {
  const relative = path.relative(dist, file).split(path.sep).join('/');
  if (relative === 'index.html') return '/';
  return `/${relative.replace(/\.html$/, '')}`;
}

const pages = new Map();
for (const file of htmlFiles) {
  const tree = fromHtml(readFileSync(file, 'utf8'));
  const ids = new Map();
  const links = [];
  let canonical = null;
  visit(tree, 'element', (node) => {
    const { id, href, src, content, property, rel } = node.properties;
    if (typeof id === 'string') ids.set(id, (ids.get(id) ?? 0) + 1);
    if (node.tagName === 'a' && typeof node.properties.name === 'string') ids.set(node.properties.name, 1);
    if (node.tagName === 'link' && Array.isArray(rel) && rel.includes('canonical')) canonical = href;
    if (typeof href === 'string') links.push({ tag: node.tagName, url: href });
    if (typeof src === 'string') links.push({ tag: node.tagName, url: src });
    // Social cards fetch these URLs, so they must exist too.
    const name = typeof property === 'string' ? property : node.properties.name;
    if (node.tagName === 'meta' && typeof content === 'string' && /^(og:(url|image)|twitter:image)$/.test(String(name))) {
      links.push({ tag: 'meta', url: content });
    }
  });
  pages.set(urlPath(file), { file, ids, links, canonical });
}

for (const [page, { canonical }] of pages) {
  if (page === '/404') continue;
  const expected = new URL(page, site).href;
  if (canonical !== expected) fail(`${page}: canonical URL is ${canonical}, expected ${expected}`);
}

for (const [page, { ids }] of pages) {
  for (const [id, count] of ids) {
    if (count > 1) fail(`${page}: id "${id}" is used ${count} times`);
  }
}

for (const file of files) {
  if (/\.(html|xml|txt|js|css|json|svg|webmanifest)$/.test(file) && readFileSync(file, 'utf8').includes(oldRepository)) {
    fail(`${path.relative(dist, file)}: names the old repository ${oldRepository}`);
  }
}

/**
 * Whether each line, fed in order, is part of a fenced code block. Same rules as fenceTracker() in
 * src/lib/repo/tables.ts: a fence closes only with the same character, at least as many of them.
 */
function fenceTracker() {
  let open = null;
  return (line) => {
    const match = /^\s*(`{3,}|~{3,})(.*)$/.exec(line);
    if (open === null) {
      if (match === null || (match[1].startsWith('`') && match[2].includes('`'))) return false;
      open = { char: match[1][0], length: match[1].length };
      return true;
    }
    if (match !== null && match[1][0] === open.char && match[1].length >= open.length && match[2].trim() === '') open = null;
    return true;
  };
}

/**
 * A heading's text as GitHub slugs it: code spans keep their text (underscores included), links
 * keep their label, and emphasis markers go.
 */
function headingText(markdown) {
  return markdown
    .split(/(`+[^`]*`+)/)
    .map((part) =>
      part.startsWith('`')
        ? part.replace(/^`+|`+$/g, '')
        : part
            .replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')
            .replace(/\*+/g, '')
            .replace(/(^|\W)_+|_+(?=\W|$)/g, '$1'),
    )
    .join('');
}

/** GitHub's heading ids for a Markdown file in the repository. */
const githubAnchors = new Map();
function anchorsOf(repoPath) {
  if (!githubAnchors.has(repoPath)) {
    const slugger = new GithubSlugger();
    const ids = new Set();
    const fenced = fenceTracker();
    for (const line of readFileSync(path.join(repoRoot, repoPath), 'utf8').split('\n')) {
      if (fenced(line)) continue;
      const heading = /^#{1,6}\s+(.+?)\s*#*\s*$/.exec(line);
      if (heading) ids.add(slugger.slug(headingText(heading[1])));
    }
    githubAnchors.set(repoPath, ids);
  }
  return githubAnchors.get(repoPath);
}

let expectedCommit;
/** The commit the build pins links to, found the same way as src/lib/repo/commit.ts finds it. */
function siteCommit() {
  if (expectedCommit === undefined) {
    const fromEnv = [process.env.CODEPAIL_COMMIT, process.env.VERCEL_GIT_COMMIT_SHA].map((v) => v?.trim()).find(Boolean);
    try {
      expectedCommit =
        fromEnv ??
        execFileSync('git', ['--no-optional-locks', '-C', repoRoot, 'rev-parse', 'HEAD'], {
          encoding: 'utf8',
          stdio: ['ignore', 'pipe', 'pipe'],
        }).trim();
    } catch {
      expectedCommit = null;
    }
  }
  return expectedCommit;
}

function checkRepositoryLink(page, url, kind, ref, repoPath, fragment) {
  if (ref !== 'main') {
    const expected = siteCommit();
    if (expected === null) fail(`${page}: ${url} is pinned to a commit, and the repository's commit is unknown. Set CODEPAIL_COMMIT.`);
    else if (ref !== expected) fail(`${page}: ${url} is pinned to ${ref.slice(0, 7)}, not ${expected.slice(0, 7)}, the commit the site describes`);
  }
  const target = path.join(repoRoot, decodeURIComponent(repoPath));
  if (!existsSync(target)) return fail(`${page}: ${url} points to ${repoPath}, which is not in the repository`);
  const isFolder = statSync(target).isDirectory();
  if (isFolder !== (kind === 'tree')) {
    fail(`${page}: ${url} uses /${kind}/ for a ${isFolder ? 'folder' : 'file'}`);
  }
  if (!fragment || isFolder) return;
  const lines = /^L(\d+)(?:-L(\d+))?$/.exec(fragment);
  if (lines) {
    const text = readFileSync(target, 'utf8');
    const count = text.split('\n').length - (text.endsWith('\n') ? 1 : 0);
    const last = Number(lines[2] ?? lines[1]);
    if (Number(lines[1]) < 1 || last < Number(lines[1]) || last > count) {
      fail(`${page}: ${url} links to lines ${fragment.replace(/L/g, '')}, which ${repoPath} does not have`);
    }
  } else if (repoPath.endsWith('.md') && !anchorsOf(repoPath).has(fragment)) {
    fail(`${page}: ${url} links to #${fragment}, which ${repoPath} has no heading for`);
  }
}

const staticFiles = new Set(files.map((file) => `/${path.relative(dist, file).split(path.sep).join('/')}`));
let internal = 0;
let repository = 0;
let external = 0;

for (const [page, { links }] of pages) {
  for (const { url } of links) {
    const resolved = new URL(url, new URL(page, site));
    if (resolved.origin !== site.origin) {
      const match = repositoryFileLink.exec(url);
      if (match) {
        repository++;
        checkRepositoryLink(page, url, match[1], match[2], match[3], match[4]);
      } else if (/^https?:/.test(resolved.protocol)) {
        external++;
      }
      continue;
    }
    internal++;
    const target = decodeURIComponent(resolved.pathname);
    if (target !== '/' && target.endsWith('/')) fail(`${page}: ${url} has a trailing slash; the site serves ${target.slice(0, -1)}`);
    if (target.endsWith('.html')) fail(`${page}: ${url} ends in .html; the site serves clean URLs`);
    const targetPage = pages.get(target);
    if (targetPage === undefined) {
      if (!staticFiles.has(target)) fail(`${page}: ${url} points to ${target}, which the build does not have`);
      continue;
    }
    const fragment = decodeURIComponent(resolved.hash.slice(1));
    if (fragment && !targetPage.ids.has(fragment)) fail(`${page}: ${url} points to #${fragment}, which ${target} has no id for`);
  }
}

// The sitemap lists every page but the 404 page, and nothing else.
const sitemapFiles = files.filter((file) => /sitemap-\d+\.xml$/.test(file));
const listed = new Set(
  sitemapFiles.flatMap((file) => [...readFileSync(file, 'utf8').matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => new URL(m[1]).pathname)),
);
for (const page of pages.keys()) {
  if (page !== '/404' && !listed.has(page)) fail(`sitemap: ${page} is missing`);
}
for (const page of listed) {
  if (!pages.has(page)) fail(`sitemap: ${page} has no page`);
}

if (errors.length > 0) {
  console.error(`${errors.length} link problem${errors.length === 1 ? '' : 's'}:\n${errors.map((e) => `- ${e}`).join('\n')}`);
  process.exit(1);
}
console.log(
  `Links OK: ${pages.size} pages, ${internal} internal links, ${repository} links to repository files. ${external} other external links are checked in CI.`,
);
