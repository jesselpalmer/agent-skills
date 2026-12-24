#!/usr/bin/env node
/**
 * Checks the built site without a network: every internal link and fragment, every link to a
 * file in this repository on GitHub (against the checkout, including heading anchors and line
 * numbers, and pinned to the commit the site describes), canonical and social URLs, the sitemap,
 * duplicate ids, and that no file names the repository's old name. The Markdown copies of the
 * pages and llms.txt are checked the same way: each page's copy exists, and every link in them
 * leads somewhere. Other external links are checked separately in CI, because they need the
 * network and can fail for reasons outside this repository.
 *
 * Every link to a file in the repository must point into website/ or one of the inputs in
 * src/lib/repo/inputs.ts, read as src/lib/repo/files.ts reads files (refusal), since a change
 * anywhere else would not build the site again. Links to lines at the commit the recorded runs ran
 * on are the exception, since what a commit holds never changes. Every link, those included, must
 * write its path in normal form (unwritten) and name the file itself, not reach it through a
 * symbolic link, its own or a folder's, since GitHub shows only where a link points. A link to the
 * repository's files that this check can't read, such as a raw file, HEAD, a short hash, or a
 * file's history or blame, is refused (isRepositoryFileForm). The repository's other GitHub pages,
 * such as a commit, an issue or a run, are external links.
 *
 * Every other link must be http, https, or mailto: with an address, the schemes the site keeps
 * from the repository's Markdown (SAFE_SCHEMES in src/lib/markdown.ts). Nothing can check where
 * another scheme leads, or that an address takes mail.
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
import { fromMarkdown } from 'mdast-util-from-markdown';
import { visit } from 'unist-util-visit';
import { parse as parseYaml } from 'yaml';
import { realPath, refusal } from '../src/lib/repo/files.ts';
import { normalPath } from '../src/lib/repo/inputs.ts';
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
  let markdown = null;
  visit(tree, 'element', (node) => {
    const { id, href, src, content, property, rel } = node.properties;
    if (typeof id === 'string') ids.set(id, (ids.get(id) ?? 0) + 1);
    if (node.tagName === 'a' && typeof node.properties.name === 'string') ids.set(node.properties.name, 1);
    if (node.tagName === 'link' && Array.isArray(rel) && rel.includes('canonical')) canonical = href;
    if (node.tagName === 'link' && Array.isArray(rel) && rel.includes('alternate') && node.properties.type === 'text/markdown') markdown = href;
    if (typeof href === 'string') links.push({ tag: node.tagName, url: href });
    if (typeof src === 'string') links.push({ tag: node.tagName, url: src });
    // Social cards fetch these URLs, so they must exist too.
    const name = typeof property === 'string' ? property : node.properties.name;
    if (node.tagName === 'meta' && typeof content === 'string' && /^(og:(url|image)|twitter:image)$/.test(String(name))) {
      links.push({ tag: 'meta', url: content });
    }
  });
  pages.set(urlPath(file), { file, ids, links, canonical, markdown });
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
  if (/\.(html|md|xml|txt|js|css|json|svg|webmanifest)$/.test(file) && readFileSync(file, 'utf8').includes(oldRepository)) {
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

/**
 * Runs git in the repository being checked. LC_ALL=C keeps git's messages in English, since
 * missingCommit and the messages below read them. GIT_LITERAL_PATHSPECS reads a path as a name,
 * never as a pattern or as magic such as :(top), and maxBuffer leaves room for a large file.
 */
const git = (args) =>
  execFileSync('git', ['--no-optional-locks', '-C', repoRoot, ...args], {
    encoding: 'utf8',
    stdio: ['ignore', 'pipe', 'pipe'],
    maxBuffer: 64 * 1024 * 1024,
    env: { ...process.env, LC_ALL: 'C', GIT_LITERAL_PATHSPECS: '1' },
  });

/** The first line git wrote to stderr when it failed, or the error's own message if git wrote nothing, such as when git is not installed. */
const gitSaid = (error) => String(error?.stderr ?? '').trim().split('\n')[0] || String(error?.message ?? error);

let expectedCommit;
let unknownCommit = '';
/**
 * The commit the build pins links to, found the same way as src/lib/repo/commit.ts finds it, or
 * null when git can't say (unknownCommit then holds why).
 */
function siteCommit() {
  if (expectedCommit === undefined) {
    const fromEnv = [process.env.CODEPAIL_COMMIT, process.env.VERCEL_GIT_COMMIT_SHA].map((v) => v?.trim()).find(Boolean);
    try {
      expectedCommit = fromEnv ?? git(['rev-parse', 'HEAD']).trim();
    } catch (error) {
      expectedCommit = null;
      unknownCommit = gitSaid(error);
    }
  }
  return expectedCommit;
}

let recordingCommit;
/**
 * The commit the recorded runs ran on (recording.commit in website/src/data/demos.yaml of the
 * repository being checked), which pages may link to for what the runs found.
 */
function runsCommit() {
  if (recordingCommit === undefined) {
    const file = path.join(repoRoot, 'website', 'src', 'data', 'demos.yaml');
    if (!existsSync(file)) {
      recordingCommit = null;
      fail('website/src/data/demos.yaml is missing. Its recording.commit names the commit the recorded runs ran on, which pages link to.');
    } else {
      const commit = parseYaml(readFileSync(file, 'utf8'))?.recording?.commit;
      recordingCommit = typeof commit === 'string' && /^[0-9a-f]{40}$/.test(commit) ? commit : null;
      if (recordingCommit === null) fail('website/src/data/demos.yaml: recording.commit should be the full hash of the commit the runs ran on');
    }
  }
  return recordingCommit;
}

const commits = new Map();
/**
 * Why the repository can't show a commit, or null when it has it. A commit git has never heard of
 * is most likely one no fetched branch holds, or one a shallow clone left out. Fetching it by its
 * hash gets either, if origin has it. Any other failure is git's own message.
 */
function missingCommit(ref) {
  if (!commits.has(ref)) {
    try {
      git(['cat-file', '-e', `${ref}^{commit}`]);
      commits.set(ref, null);
    } catch (error) {
      const said = gitSaid(error);
      commits.set(
        ref,
        /Not a valid object name/.test(said)
          ? `which this clone doesn't have. Get it with: git fetch origin ${ref}. git: ${said}`
          : `which git could not look up. git: ${said}`,
      );
    }
  }
  return commits.get(ref);
}

/**
 * A link to lines of a file at the recorded runs' commit, with its path in normal form
 * (unwritten): the file must exist there and have those lines.
 */
function checkRecordingLink(page, url, ref, repoPath, fragment) {
  const short = ref.slice(0, 7);
  const missing = missingCommit(ref);
  if (missing !== null) return fail(`${page}: ${url} points to commit ${short}, ${missing}`);
  if (repoPath === '') return fail(`${page}: ${url} links to the recorded runs' commit without naming a file`);
  // ls-tree names the entry at the path with its mode and its object: 100644 or 100755 for a file,
  // 120000 for a symbolic link, 040000 for a folder, 160000 for a submodule. A path through a
  // folder's link names no entry. The file is then read by its object, so what is read is what was
  // checked: git show would print a folder as a list of its files and a link as the path it points
  // to, which have lines too.
  let listing;
  try {
    listing = git(['ls-tree', '-z', ref, '--', repoPath]);
  } catch (error) {
    return fail(`${page}: ${url} points to ${repoPath}, which git could not look up at commit ${short}. git: ${gitSaid(error)}`);
  }
  const entry = listing
    .split('\0')
    .map((line) => /^(\d{6}) \w+ ([0-9a-f]+)\t(.*)$/s.exec(line))
    .find((match) => match?.[3] === repoPath);
  if (entry === undefined) return fail(`${page}: ${url} points to ${repoPath}, which commit ${short} doesn't have`);
  const [, mode, object] = entry;
  const at = `at commit ${short}`;
  if (mode === '120000') return fail(`${page}: ${url} points to ${repoPath}, which is a symbolic link ${at}. Link to the file it points to, which GitHub shows.`);
  if (mode !== '100644' && mode !== '100755') {
    const kind = mode === '040000' ? 'a folder' : mode === '160000' ? 'a submodule' : `an entry of mode ${mode}`;
    return fail(`${page}: ${url} points to ${repoPath}, which is ${kind} ${at}, not a file`);
  }
  let text;
  try {
    text = git(['cat-file', 'blob', object]);
  } catch (error) {
    return fail(`${page}: ${url} points to ${repoPath}, which git could not read at commit ${short}. git: ${gitSaid(error)}`);
  }
  const lines = /^L(\d+)(?:-L(\d+))?$/.exec(fragment ?? '');
  if (lines === null) return fail(`${page}: ${url} links to the recorded runs' commit without line numbers`);
  const count = text.split('\n').length - (text.endsWith('\n') ? 1 : 0);
  const last = Number(lines[2] ?? lines[1]);
  if (Number(lines[1]) < 1 || last < Number(lines[1]) || last > count) fail(`${page}: ${url} links to lines ${fragment.replace(/L/g, '')}, which ${repoPath} does not have ${at}`);
}

/**
 * Why a path in a link to the repository's files is not written as GitHub shows it, or null when
 * it is: inside the repository, with no . part, no part that .. undoes and no doubled slash, not
 * even right after the commit, and with a trailing slash only after a folder, in a /tree/ link.
 * git reads the other forms in ways of its own: ls-tree resolves them, git show does not. The
 * empty path is the repository's root.
 */
function unwritten(kind, repoPath) {
  if (repoPath === '') return null;
  const bare = kind === 'tree' ? repoPath.replace(/\/$/, '') : repoPath;
  const normal = normalPath(bare).replace(/^\/+/, '');
  if (normal === '..' || normal.startsWith('../')) return 'is outside the repository';
  if (normal === '' || normal === '.') return "is the repository's root. Leave the path out.";
  return bare === normal ? null : `should be written ${normal}`;
}

/**
 * Why a link may not point to a path in the repository, or null when it may: the reasons in
 * refusal (src/lib/repo/files.ts). The empty path is the repository's root (/tree/main, with or
 * without a trailing slash), which a link may name although the root is not an input.
 */
const unlinkable = (repoPath) => (repoPath === '' ? null : refusal(repoRoot, repoPath));

/**
 * The file a path the site may link to reads through a symbolic link on the way, or null when it
 * has none (realPath in src/lib/repo/files.ts). GitHub shows a link as the path it points to.
 */
function throughLink(repoPath) {
  if (repoPath === '') return null;
  const real = realPath(repoRoot, repoPath);
  return real === normalPath(repoPath) ? null : real;
}

/** GitHub's views of a repository's files. A link to one must be in the form repositoryFileLink reads. */
const FILE_VIEWS = new Set(['blob', 'tree', 'raw', 'blame', 'edit']);

/**
 * Whether a parsed URL goes to a file or folder of this repository on GitHub, in any form: under
 * one of FILE_VIEWS or the history of a path under /commits/, on github.com or www.github.com,
 * with the owner and name in any letter case, with .git or without; or any of its files on
 * raw.githubusercontent.com. Call it only for a URL repositoryFileLink did not match: what is left
 * is a form nothing here can check, so the link is refused. The repository's other pages, such as
 * a commit, an issue or a run, are ordinary external links.
 */
function isRepositoryFileForm(resolved) {
  const host = resolved.hostname.toLowerCase();
  const [owner = '', name = '', view = '', , ...rest] = resolved.pathname.split('/').slice(1).map((part) => part.toLowerCase());
  const ours = owner === 'jesselpalmer' && name.replace(/\.git$/, '') === 'codepail';
  if (host === 'raw.githubusercontent.com') return ours;
  if (host !== 'github.com' && host !== 'www.github.com') return false;
  return ours && (FILE_VIEWS.has(view) || (view === 'commits' && rest.some((part) => part !== '')));
}
const UNCHECKABLE =
  "links to the repository's files in a form this check can't follow. Write https://github.com/jesselpalmer/codepail/blob/ or /tree/, then main or the full hash of the commit the site describes, then the path, with no query other than ?plain=1";

/** Percent-decoded text, or null when an escape in it does not decode, which the caller reports as BAD_ESCAPE. */
function decoded(text) {
  try {
    return decodeURIComponent(text);
  } catch {
    return null;
  }
}
const BAD_ESCAPE = 'has a % escape that does not decode';

/** A link parsed against a base URL, or null when it is no URL at all, which the caller reports as NOT_A_URL. */
function parsed(url, base) {
  return URL.canParse(url, base) ? new URL(url, base) : null;
}
const NOT_A_URL = 'is not a valid URL';
const NOT_WEB = 'is not an http, https or mailto: link, so nothing can check where it leads. Link to a web page instead.';
const NO_ADDRESS = 'names no email address. Write it after mailto:, as in mailto:someone@example.com.';

/**
 * One address from a mailto: link's list, the part before any ?: a dot in its domain, and each of
 * the domain's parts letters, digits, hyphens and the marks some scripts write on letters, in any
 * script, starting with a letter or digit and ending with no hyphen. Characters that are not shown
 * (Default_Ignorable_Code_Point), such as joiners, soft hyphens and variation selectors, and
 * control characters are refused anywhere in it: a domain may hold them only in certain places, if
 * at all.
 * someone@example.com, someone@bücher.example and someone@उदाहरण.भारत, not someone@localhost,
 * someone@-example.com or a part that starts with a mark.
 */
const MAIL_LABEL = String.raw`[[\p{L}\p{N}]--\p{DI}](?:[[\p{L}\p{M}\p{N}\-]--\p{DI}]*[[\p{L}\p{M}\p{N}]--\p{DI}])?`;
const MAIL_ADDRESS = new RegExp(String.raw`^[^\s@,<>\p{DI}\p{Cc}]+@${MAIL_LABEL}(?:\.${MAIL_LABEL})+$`, 'v');

/** Text with each character that is not shown, control characters included, written as \u{...}, so a message shows where it is. */
const visible = (text) => text.replace(/[\p{DI}\p{Cc}]/gv, (char) => `\\u{${(char.codePointAt(0) ?? 0).toString(16).toUpperCase()}}`);

/**
 * Why a link that is not on this site and not to the repository's files fails, or null when it
 * passes: http and https links pass (check-external-links.mjs fetches the HTML pages' <a> links in
 * CI), and so do mailto: links that name one address, or several separated by commas.
 */
function otherLinkProblem(resolved) {
  if (/^https?:$/.test(resolved.protocol)) return null;
  if (resolved.protocol !== 'mailto:') return NOT_WEB;
  const to = decoded(resolved.pathname);
  if (to === null) return BAD_ESCAPE;
  if (to.trim() === '') return NO_ADDRESS;
  const wrong = to
    .split(',')
    // Only spaces, as after a comma, so a character that is not shown, at either end, is checked.
    .map((part) => part.replace(/^ +| +$/g, ''))
    .find((part) => !MAIL_ADDRESS.test(part));
  if (wrong === undefined) return null;
  return wrong === '' ? 'has an empty place in its list of addresses. Separate them with one comma, as in mailto:one@example.com,two@example.com.' : `has "${visible(wrong)}" where an email address goes, as in mailto:someone@example.com.`;
}

function checkRepositoryLink(page, url, kind, ref, encodedPath, encodedFragment) {
  const repoPath = decoded(encodedPath ?? '');
  const fragment = encodedFragment === undefined ? undefined : decoded(encodedFragment);
  if (repoPath === null || fragment === null) return fail(`${page}: ${url} ${BAD_ESCAPE}`);
  if (repoPath.includes('\0')) return fail(`${page}: ${url} has a NUL character in its path, which no path can have`);
  const misspelled = unwritten(kind, repoPath);
  if (misspelled !== null) return fail(`${page}: ${url} points to ${repoPath}, which ${misspelled}`);
  if (ref !== 'main') {
    const expected = siteCommit();
    if (ref !== expected && kind === 'blob' && ref === runsCommit()) return checkRecordingLink(page, url, ref, repoPath, fragment);
    if (expected === null) fail(`${page}: ${url} is pinned to a commit, and the repository's commit is unknown (git: ${unknownCommit}). Set CODEPAIL_COMMIT.`);
    else if (ref !== expected) fail(`${page}: ${url} is pinned to ${ref.slice(0, 7)}, not ${expected.slice(0, 7)}, the commit the site describes`);
  }
  const refused = unlinkable(repoPath);
  if (refused !== null) return fail(`${page}: ${url} points to ${repoPath}, but ${refused}`);
  const target = path.join(repoRoot, repoPath);
  // Missing first: realPath keeps a missing end, so a file missing behind a folder's link would
  // come back as a file to link to instead.
  if (!existsSync(target)) return fail(`${page}: ${url} points to ${repoPath}, which is not in the repository`);
  const linked = throughLink(repoPath);
  if (linked !== null) return fail(`${page}: ${url} points to ${repoPath}, which is read through a symbolic link as ${linked}. Link to ${linked} itself, which GitHub shows.`);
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
    const resolved = parsed(url, new URL(page, site));
    if (resolved === null) {
      fail(`${page}: ${url} ${NOT_A_URL}`);
      continue;
    }
    if (resolved.origin !== site.origin) {
      const match = repositoryFileLink.exec(url);
      if (match) {
        repository++;
        checkRepositoryLink(page, url, match[1], match[2], match[3], match[4]);
      } else if (isRepositoryFileForm(resolved)) {
        fail(`${page}: ${url} ${UNCHECKABLE}`);
      } else {
        const problem = otherLinkProblem(resolved);
        if (problem !== null) fail(`${page}: ${url} ${problem}`);
        else if (resolved.protocol !== 'mailto:') external++;
      }
      continue;
    }
    internal++;
    const target = decoded(resolved.pathname);
    const fragment = decoded(resolved.hash.slice(1));
    if (target === null || fragment === null) {
      fail(`${page}: ${url} ${BAD_ESCAPE}`);
      continue;
    }
    if (target !== '/' && target.endsWith('/')) fail(`${page}: ${url} has a trailing slash; the site serves ${target.slice(0, -1)}`);
    if (target.endsWith('.html')) fail(`${page}: ${url} ends in .html; the site serves clean URLs`);
    const targetPage = pages.get(target);
    if (targetPage === undefined) {
      if (!staticFiles.has(target)) fail(`${page}: ${url} points to ${target}, which the build does not have`);
      continue;
    }
    if (fragment && !targetPage.ids.has(fragment)) fail(`${page}: ${url} points to #${fragment}, which ${target} has no id for`);
  }
}

// Every page but the 404 page announces its Markdown copy, and the copy is in the build.
for (const [page, { markdown }] of pages) {
  if (page === '/404') {
    if (markdown !== null) fail(`${page}: announces a Markdown copy, which a page that is not indexed should not have`);
    continue;
  }
  if (markdown === null) fail(`${page}: has no <link rel="alternate" type="text/markdown"> for its Markdown copy`);
  else if (!staticFiles.has(markdown)) fail(`${page}: its Markdown copy ${markdown} is not in the build`);
}

/** The page a Markdown copy was made from, by the copy's path: /index.md is /, /skills/ci.md is /skills/ci. */
const copies = new Map([...pages].filter(([, { markdown }]) => markdown !== null).map(([page, { markdown }]) => [markdown, page]));

/** The links in Markdown text as a CommonMark parser reads them: links, autolinks, images and link definitions, none in code. */
function markdownLinks(text) {
  const urls = [];
  visit(fromMarkdown(text), (node) => {
    if (node.type === 'link' || node.type === 'image' || node.type === 'definition') urls.push(node.url);
  });
  return urls;
}

let inCopies = 0;
const textFiles = files.filter((f) => /\.(md|txt)$/.test(f) && path.basename(f) !== 'robots.txt');
for (const file of textFiles) {
  const where = `/${path.relative(dist, file).split(path.sep).join('/')}`;
  const text = readFileSync(file, 'utf8');
  if (where.endsWith('.md') && !copies.has(where)) fail(`${where}: no page announces this Markdown copy`);
  for (const url of markdownLinks(text)) {
    inCopies++;
    if (url.startsWith('#')) {
      // A link within the page the copy was made from.
      const page = pages.get(copies.get(where) ?? '');
      const id = decoded(url.slice(1));
      if (page === undefined) fail(`${where}: ${url} is a link within a page, in a file that is no page's copy`);
      else if (id === null) fail(`${where}: ${url} ${BAD_ESCAPE}`);
      else if (!page.ids.has(id)) fail(`${where}: ${url} points to an id that ${copies.get(where)} does not have`);
      continue;
    }
    const resolved = parsed(url, site);
    if (resolved === null) {
      fail(`${where}: ${url} ${NOT_A_URL}`);
      continue;
    }
    if (resolved.origin !== site.origin) {
      const match = repositoryFileLink.exec(url);
      if (match) checkRepositoryLink(where, url, match[1], match[2], match[3], match[4]);
      else if (isRepositoryFileForm(resolved)) fail(`${where}: ${url} ${UNCHECKABLE}`);
      else {
        const problem = otherLinkProblem(resolved);
        if (problem !== null) fail(`${where}: ${url} ${problem}`);
      }
      continue;
    }
    if (url !== resolved.href) fail(`${where}: ${url} should be an absolute URL on ${site.origin}, so it works wherever the file is read`);
    const target = decoded(resolved.pathname);
    const id = decoded(resolved.hash.slice(1));
    if (target === null || id === null) {
      fail(`${where}: ${url} ${BAD_ESCAPE}`);
      continue;
    }
    if (target.endsWith('.md')) {
      const page = copies.get(target);
      if (page === undefined || !staticFiles.has(target)) fail(`${where}: ${url} points to ${target}, which is no page's Markdown copy`);
      else if (id !== '' && !pages.get(page).ids.has(id)) fail(`${where}: ${url} points to an id that ${page} does not have`);
    } else if (!pages.has(target) && !staticFiles.has(target)) {
      fail(`${where}: ${url} points to ${target}, which the build does not have`);
    }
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
  `Links OK: ${pages.size} pages, ${internal} internal links, ${repository} links to repository files, ${inCopies} links in ${textFiles.length} Markdown and text files. ${external} other external links are checked in CI.`,
);
