import { spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { afterEach, describe, expect, test } from 'vitest';
import { gitEnv, gitIn } from './git.ts';

/**
 * scripts/check-links.mjs against a small built site and repository written here, so each problem
 * it looks for is shown being reported. `npm run check:links` only ever sees a site that passes.
 */
const script = path.resolve('scripts', 'check-links.mjs');
const repo = 'https://github.com/jesselpalmer/codepail';

/** Where a page's Markdown copy is: /index.md for the home page, the path plus .md for the others. */
const copyOf = (urlPath: string) => (urlPath === '/' ? '/index.md' : `${urlPath}.md`);

/**
 * A built page with the canonical URL check-links expects, unless the test passes another, and the
 * link to its Markdown copy, unless the test passes null.
 */
function page(urlPath: string, body: string, canonical = `https://codepail.dev${urlPath}`, markdown: string | null = copyOf(urlPath)): string {
  const alternate = markdown === null ? '' : `<link rel="alternate" type="text/markdown" href="${markdown}">`;
  return `<!doctype html><html lang="en"><head><title>t</title><link rel="canonical" href="${canonical}">${alternate}</head><body>${body}</body></html>`;
}

function sitemap(paths: string[]): string {
  const urls = paths.map((p) => `<url><loc>https://codepail.dev${p}</loc></url>`).join('');
  return `<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">${urls}</urlset>`;
}

/** A site and repository that pass. Each test replaces or adds files to break one thing. */
function cleanFiles(): Record<string, string> {
  return {
    'dist/index.html': page(
      '/',
      [
        '<h1 id="top">Home</h1>',
        '<a href="/skills">Skills</a>',
        '<a href="/skills#ci">ci</a>',
        '<a href="#top">Top</a>',
        '<a href="/favicon.svg">Icon</a>',
        `<a href="${repo}/blob/main/README.md#install">Install</a>`,
        `<a href="${repo}/blob/main/README.md#the-skip_ci-flag">Code span heading</a>`,
        `<a href="${repo}/blob/main/README.md#L3">Line link</a>`,
        `<a href="${repo}/tree/main/skills">Skills folder</a>`,
        `<a href="${repo}/tree/main/skills/">Skills folder, with a slash</a>`,
        `<a href="${repo}/tree/main">Repository</a>`,
        '<a href="https://example.com/">Elsewhere</a>',
        '<a href="mailto:someone@example.invalid?subject=Codepail">Mail</a>',
        '<a href="mailto:one@example.invalid, two@example.invalid">Mail both</a>',
        '<a href="mailto:someone@b\u00fccher.example">Mail, in another script</a>',
        // Devanagari joins its letters with marks, as the vowel signs here.
        '<a href="mailto:someone@\u0909\u0926\u093e\u0939\u0930\u0923.\u092d\u093e\u0930\u0924">Mail, in a script with marks</a>',
        '<a href="mailto:team@Mail-2.Example.com">Mail, with capitals, a digit and a hyphen</a>',
      ].join(''),
    ),
    'dist/skills.html': page('/skills', '<h2 id="ci">ci</h2><a href="/">Home</a>'),
    // The 404 page is served at any path, so its canonical URL is not compared with its own.
    'dist/404.html': page('/404', '<a href="/">Home</a>', 'https://codepail.dev/', null),
    'dist/index.md': `# Home\n\n[Skills](https://codepail.dev/skills.md#ci), [top](https://codepail.dev/index.md#top) and [Install](${repo}/blob/main/README.md#install).\n\n\`[not a link](nowhere)\`\n`,
    'dist/skills.md': '# Skills\n\n```text\n[not a link](nowhere)\n```\n',
    'dist/llms.txt': '# Codepail\n\n- [Home](https://codepail.dev/index.md): the home page\n- [Elsewhere](https://example.com/)\n- [Mail](mailto:someone@example.invalid)\n',
    'dist/favicon.svg': '<svg xmlns="http://www.w3.org/2000/svg"></svg>',
    'dist/sitemap-0.xml': sitemap(['/', '/skills']),
    'repo/README.md': [
      '# Codepail',
      '',
      '## Install',
      '',
      '## The `skip_ci` flag',
      '',
      '```markdown',
      '## Not a heading',
      '```',
      '',
    ].join('\n'),
    'repo/skills/ci/SKILL.md': '# ci\n',
  };
}

const folders: string[] = [];
afterEach(() => {
  for (const folder of folders.splice(0)) rmSync(folder, { recursive: true, force: true });
});

/** Writes files under a folder, made with their folders; null leaves a file out. */
function write(root: string, files: Record<string, string | null>) {
  for (const [file, text] of Object.entries(files)) {
    if (text === null) continue;
    mkdirSync(path.dirname(path.join(root, file)), { recursive: true });
    writeFileSync(path.join(root, file), text);
  }
}

/** A throwaway folder with the clean site and repository, changed as given. */
function fixture(changes: Record<string, string | null> = {}): string {
  const root = mkdtempSync(path.join(tmpdir(), 'codepail-links-'));
  folders.push(root);
  write(root, { ...cleanFiles(), ...changes });
  return root;
}

/**
 * Runs check-links on a fixture. The commit the site describes comes from `commit`, as
 * CODEPAIL_COMMIT; without it the script asks git, as a local build does. `more` is added to the
 * script's environment, such as PATH: '' to leave it no git to ask.
 */
function check(root: string, commit?: string, more: NodeJS.ProcessEnv = {}) {
  const env = gitEnv(more);
  delete env['CODEPAIL_COMMIT'];
  delete env['VERCEL_GIT_COMMIT_SHA'];
  if (commit !== undefined) env['CODEPAIL_COMMIT'] = commit;
  const result = spawnSync(process.execPath, [script, path.join(root, 'dist'), path.join(root, 'repo')], { encoding: 'utf8', env });
  return { status: result.status, output: `${result.stdout}${result.stderr}` };
}

function run(changes: Record<string, string | null> = {}) {
  return check(fixture(changes));
}

function problems(changes: Record<string, string | null>): string {
  const { status, output } = run(changes);
  expect(status, output).toBe(1);
  return output;
}

describe('check-links', () => {
  test('passes a site whose links all resolve, and counts them', () => {
    const { status, output } = run();
    expect(status, output).toBe(0);
    // mailto: links pass but are not counted as external links, which CI fetches.
    expect(output).toContain('Links OK: 3 pages, 11 internal links, 6 links to repository files, 6 links in 3 Markdown and text files. 1 other external links');
  });

  test('reads images, autolinks and link definitions in Markdown, not only inline links', () => {
    const output = problems({
      'dist/index.md': '# Home\n\n![Logo](https://codepail.dev/logo.svg)\n\n<https://codepail.dev/gone>\n\n[Skills][s]\n\n[s]: https://codepail.dev/nowhere.md\n',
    });
    expect(output).toContain('/index.md: https://codepail.dev/logo.svg points to /logo.svg, which the build does not have');
    expect(output).toContain('/index.md: https://codepail.dev/gone points to /gone, which the build does not have');
    expect(output).toContain("/index.md: https://codepail.dev/nowhere.md points to /nowhere.md, which is no page's Markdown copy");
  });

  test("checks a link to the recorded runs' commit against website/src/data/demos.yaml in the repository it checks", () => {
    const commit = 'a'.repeat(40);
    const linked = { 'dist/skills.html': page('/skills', `<h2 id="ci">ci</h2><a href="${repo}/blob/${commit}/install.py#L1">At the recording</a>`) };
    expect(problems({ ...linked, 'repo/website/src/data/demos.yaml': 'recording:\n  commit: abc\n' })).toContain('website/src/data/demos.yaml: recording.commit should be the full hash');
    expect(problems(linked)).toContain('website/src/data/demos.yaml is missing. Its recording.commit names the commit the recorded runs ran on');
    // The fixture is no git repository, so git can't look up any commit, and says why.
    expect(problems({ ...linked, 'repo/website/src/data/demos.yaml': `recording:\n  commit: ${commit}\n` })).toContain('points to commit aaaaaaa, which git could not look up. git: fatal: not a git repository');
  });

  test('says why the commit the site describes is unknown when git has no answer', () => {
    const pinned = { 'dist/skills.html': page('/skills', `<h2 id="ci">ci</h2><a href="${repo}/blob/${'c'.repeat(40)}/README.md">Pinned</a>`) };
    expect(problems(pinned)).toContain("is pinned to a commit, and the repository's commit is unknown (git: fatal: not a git repository");
    // With no git to ask, it says that instead.
    const { status, output } = check(fixture(pinned), undefined, { PATH: '' });
    expect(status).toBe(1);
    expect(output).toContain("the repository's commit is unknown (git: spawnSync git ENOENT)");
  });

  test('reports a repository link to a file the site is not built from, which would not rebuild it when it changed', () => {
    const links = ['AGENTS.md', 'README.md.bak', 'website/package.json', 'skills/ci/NOTES.md', 'skills/ci/GONE.md'].map((file) => `${repo}/blob/main/${file}`);
    const root = fixture({
      'repo/AGENTS.md': '# Agents\n',
      'repo/README.md.bak': '# Old\n',
      'repo/website/package.json': '{}\n',
      'dist/skills.html': page('/skills', `<h2 id="ci">ci</h2>${links.map((link) => `<a href="${link}">x</a>`).join('')}`),
    });
    // A link in an input is read as the file it points to, as files.ts reads it.
    symlinkSync(path.join('..', '..', 'AGENTS.md'), path.join(root, 'repo', 'skills', 'ci', 'NOTES.md'));
    symlinkSync('missing.md', path.join(root, 'repo', 'skills', 'ci', 'GONE.md'));
    const { status, output } = check(root);
    expect(status, output).toBe(1);
    expect(output).toContain(`${repo}/blob/main/AGENTS.md points to AGENTS.md, but AGENTS.md is outside website/ and the inputs in src/lib/repo/inputs.ts, so a change to it would not build the site again.`);
    // Compared by whole names: README.md is an input, README.md.bak is not.
    expect(output).toContain(`${repo}/blob/main/README.md.bak points to README.md.bak, but README.md.bak is outside website/`);
    expect(output).toContain(`${repo}/blob/main/skills/ci/NOTES.md points to skills/ci/NOTES.md, but skills/ci/NOTES.md is read through a symbolic link as AGENTS.md, which is outside website/`);
    expect(output).toContain(`${repo}/blob/main/skills/ci/GONE.md points to skills/ci/GONE.md, but skills/ci/GONE.md is a symbolic link to missing.md, which does not exist.`);
    expect(output).not.toContain('website/package.json, but');
    expect(output).toContain('4 link problems:');
  });

  test('reports a path that is not written as GitHub shows it', () => {
    const links = [
      `${repo}/blob/main/skills//ci/SKILL.md`,
      `${repo}/blob/main/README.md/`,
      `${repo}/tree/main/skills/./ci`,
      `${repo}/blob/main/skills/ci/../ci/SKILL.md`,
      `${repo}/tree/main/.`,
      `${repo}/blob/main//README.md`,
      `${repo}/tree/main//`,
      `${repo}/blob/main/skills/../../README.md`,
    ];
    const output = problems({ 'dist/skills.html': page('/skills', `<h2 id="ci">ci</h2>${links.map((link) => `<a href="${link}">x</a>`).join('')}`) });
    expect(output).toContain(`${repo}/blob/main/skills//ci/SKILL.md points to skills//ci/SKILL.md, which should be written skills/ci/SKILL.md`);
    expect(output).toContain(`${repo}/blob/main/README.md/ points to README.md/, which should be written README.md`);
    expect(output).toContain(`${repo}/tree/main/skills/./ci points to skills/./ci, which should be written skills/ci`);
    expect(output).toContain(`${repo}/blob/main/skills/ci/../ci/SKILL.md points to skills/ci/../ci/SKILL.md, which should be written skills/ci/SKILL.md`);
    expect(output).toContain(`${repo}/tree/main/. points to ., which is the repository's root. Leave the path out.`);
    // A doubled slash right after the commit too, though the path would then start with one.
    expect(output).toContain(`${repo}/blob/main//README.md points to /README.md, which should be written README.md`);
    expect(output).toContain(`${repo}/tree/main// points to /, which is the repository's root. Leave the path out.`);
    expect(output).toContain(`${repo}/blob/main/skills/../../README.md points to skills/../../README.md, which is outside the repository`);
    expect(output).toContain(`${links.length} link problems:`);
  });

  test('reports a link to an input reached through a symbolic link, and names the file to link to, since GitHub shows only the link', () => {
    const links = ['skills/ci/README.md', 'skills/ci/shared/notes.md', 'skills/ci/shared/GONE.md'].map((file) => `${repo}/blob/main/${file}`);
    const root = fixture({
      'repo/skills/shared/notes.md': '# Notes\n',
      'dist/skills.html': page('/skills', `<h2 id="ci">ci</h2>${links.map((link) => `<a href="${link}">x</a>`).join('')}`),
    });
    // The file's own link, and a folder's link on the way.
    symlinkSync(path.join('..', '..', 'README.md'), path.join(root, 'repo', 'skills', 'ci', 'README.md'));
    symlinkSync(path.join('..', 'shared'), path.join(root, 'repo', 'skills', 'ci', 'shared'));
    const { status, output } = check(root);
    expect(status, output).toBe(1);
    expect(output).toContain(`${repo}/blob/main/skills/ci/README.md points to skills/ci/README.md, which is read through a symbolic link as README.md. Link to README.md itself, which GitHub shows.`);
    expect(output).toContain(`${repo}/blob/main/skills/ci/shared/notes.md points to skills/ci/shared/notes.md, which is read through a symbolic link as skills/shared/notes.md. Link to skills/shared/notes.md itself, which GitHub shows.`);
    // A file missing behind a folder's link is reported as missing, not as a file to link to instead.
    expect(output).toContain(`${repo}/blob/main/skills/ci/shared/GONE.md points to skills/ci/shared/GONE.md, which is not in the repository`);
    expect(output).toContain('3 link problems:');
  });

  test('and the same when the link is pinned to the commit the site describes, as the built pages link', () => {
    const commit = 'd'.repeat(40);
    const links = [`${repo}/blob/${commit}/AGENTS.md`, `${repo}/tree/${commit}/evals`, `${repo}/blob/${commit}/README.md`];
    const root = fixture({
      'repo/AGENTS.md': '# Agents\n',
      'repo/evals/README.md': '# Evals\n',
      'dist/skills.html': page('/skills', `<h2 id="ci">ci</h2>${links.map((link) => `<a href="${link}">x</a>`).join('')}`),
    });
    const { status, output } = check(root, commit);
    expect(status, output).toBe(1);
    expect(output).toContain(`${repo}/blob/${commit}/AGENTS.md points to AGENTS.md, but AGENTS.md is outside website/`);
    expect(output).toContain(`${repo}/tree/${commit}/evals points to evals, but evals is outside website/`);
    expect(output).toContain('2 link problems:');
  });

  test("reports a link to the repository's files in a form it can't follow, since nothing would check it", () => {
    const links = [
      `${repo}/blob/main/README.md?raw=true`,
      `${repo}/raw/main/README.md`,
      `${repo}/blame/main/README.md`,
      `${repo}/edit/main/README.md`,
      `${repo}/commits/main/README.md`,
      `${repo}/blob/HEAD/README.md`,
      `${repo}/blob/abc1234/README.md`,
      `${repo}/tree/HEAD/skills`,
      `${repo}/tree/abc1234/skills`,
      `${repo}/tree/main/skills?tab=readme`,
      'http://github.com/jesselpalmer/codepail/blob/main/README.md',
      'https://www.github.com/jesselpalmer/codepail/blob/main/README.md',
      '//github.com/jesselpalmer/codepail/blob/main/README.md',
      'https://github.com/jesselpalmer/codepail.git/blob/main/README.md',
      'https://github.com/JesseLPalmer/codepail/blob/main/README.md',
      'https://raw.githubusercontent.com/jesselpalmer/codepail/main/README.md',
    ];
    // The repository's other pages are external links, which CI checks with the network.
    const pages = [`${repo}/commits/main`, `${repo}/issues/1`, `${repo}/actions/runs/1`];
    const raw = 'https://raw.githubusercontent.com/jesselpalmer/codepail/main/install.py';
    const output = problems({
      'dist/skills.html': page('/skills', `<h2 id="ci">ci</h2>${[...links, ...pages].map((link) => `<a href="${link}">x</a>`).join('')}`),
      'dist/skills.md': `# Skills\n\n[The installer](${raw})\n`,
    });
    for (const link of links) expect(output).toContain(`/skills: ${link} links to the repository's files in a form this check can't follow`);
    expect(output).toContain(`/skills.md: ${raw} links to the repository's files in a form this check can't follow`);
    for (const link of pages) expect(output).not.toContain(`${link} `);
    expect(output).toContain(`${links.length + 1} link problems:`);
  });

  test("reports a % escape that does not decode and a link that is no URL, and goes on checking", () => {
    const output = problems({
      'dist/skills.html': page(
        '/skills',
        `<h2 id="ci">ci</h2><a href="${repo}/blob/main/skills/%E0%A4%A">x</a><a href="${repo}/blob/main/README.md#%E0">x</a><a href="/skills%E0">x</a><a href="/skills#%E0">x</a><a href="https://exa mple.com/">x</a><a href="/install">x</a>`,
      ),
      'dist/index.md': '# Home\n\n[Bad](https://codepail.dev/skills.md#%E0) and [no URL](<https://exa mple.com/>)\n',
    });
    expect(output).toContain(`/skills: ${repo}/blob/main/skills/%E0%A4%A has a % escape that does not decode`);
    expect(output).toContain(`/skills: ${repo}/blob/main/README.md#%E0 has a % escape that does not decode`);
    expect(output).toContain('/skills: /skills%E0 has a % escape that does not decode');
    expect(output).toContain('/skills: /skills#%E0 has a % escape that does not decode');
    expect(output).toContain('/skills: https://exa mple.com/ is not a valid URL');
    expect(output).toContain('/index.md: https://codepail.dev/skills.md#%E0 has a % escape that does not decode');
    expect(output).toContain('/index.md: https://exa mple.com/ is not a valid URL');
    expect(output).toContain('/skills: /install points to /install, which the build does not have');
    expect(output).toContain('8 link problems:');
  });

  test('reports a link on a page that is no web link, or a mailto: link with no address, which nothing would check', () => {
    const links = [
      'mailto:nobody',
      'mailto:?subject=Hi',
      'mailto:someone@localhost',
      'mailto:a%ZZ@example.invalid',
      'mailto:one@example.invalid,nobody',
      'mailto:one@example.invalid,',
      'mailto:%3Ca@example.invalid%3E',
      'mailto:a@example.invalid%3E',
      // A part of the domain that starts with a mark on its own or a hyphen, ends with a hyphen, or holds a joiner.
      'mailto:someone@%CC%81.com',
      'mailto:someone@-example.com',
      'mailto:someone@example-.com',
      'mailto:team@example.com%E2%80%8D',
      // Other characters that are not shown: a combining grapheme joiner, and a byte order mark at the end.
      'mailto:someone@exa%CD%8Fmple.com',
      'mailto:someone@example.com%EF%BB%BF',
      // And before the @: a zero-width space, and a soft hyphen.
      'mailto:%E2%80%8Bsomeone@example.com',
      'mailto:some%C2%ADone@example.com',
      // And a control character.
      'mailto:some%01one@example.com',
      'javascript:void(0)',
    ];
    const output = problems({
      'dist/skills.html': page('/skills', `<h2 id="ci">ci</h2>${links.map((link) => `<a href="${link}">x</a>`).join('')}<img src="data:image/gif;base64,R0lGODlhAQABAAAAACw=" alt="">`),
    });
    expect(output).toContain('/skills: mailto:nobody has "nobody" where an email address goes, as in mailto:someone@example.com.');
    expect(output).toContain('/skills: mailto:?subject=Hi names no email address. Write it after mailto:, as in mailto:someone@example.com.');
    expect(output).toContain('/skills: mailto:someone@localhost has "someone@localhost" where an email address goes');
    expect(output).toContain('/skills: mailto:a%ZZ@example.invalid has a % escape that does not decode');
    // Each address in a list is checked, not only one of them.
    expect(output).toContain('/skills: mailto:one@example.invalid,nobody has "nobody" where an email address goes');
    expect(output).toContain('/skills: mailto:one@example.invalid, has an empty place in its list of addresses. Separate them with one comma');
    expect(output).toContain('/skills: mailto:%3Ca@example.invalid%3E has "<a@example.invalid>" where an email address goes');
    expect(output).toContain('/skills: mailto:a@example.invalid%3E has "a@example.invalid>" where an email address goes');
    expect(output).toContain('/skills: mailto:someone@%CC%81.com has "someone@\u0301.com" where an email address goes');
    expect(output).toContain('/skills: mailto:someone@-example.com has "someone@-example.com" where an email address goes');
    expect(output).toContain('/skills: mailto:someone@example-.com has "someone@example-.com" where an email address goes');
    // Characters that are not shown are written out, so the message shows where they are.
    expect(output).toContain('/skills: mailto:team@example.com%E2%80%8D has "team@example.com\\u{200D}" where an email address goes');
    expect(output).toContain('/skills: mailto:someone@exa%CD%8Fmple.com has "someone@exa\\u{34F}mple.com" where an email address goes');
    expect(output).toContain('/skills: mailto:someone@example.com%EF%BB%BF has "someone@example.com\\u{FEFF}" where an email address goes');
    expect(output).toContain('/skills: mailto:%E2%80%8Bsomeone@example.com has "\\u{200B}someone@example.com" where an email address goes');
    expect(output).toContain('/skills: mailto:some%C2%ADone@example.com has "some\\u{AD}one@example.com" where an email address goes');
    expect(output).toContain('/skills: mailto:some%01one@example.com has "some\\u{1}one@example.com" where an email address goes');
    expect(output).toContain('/skills: javascript:void(0) is not an http, https or mailto: link, so nothing can check where it leads. Link to a web page instead.');
    expect(output).toContain('/skills: data:image/gif;base64,R0lGODlhAQABAAAAACw= is not an http, https or mailto: link');
    expect(output).toContain('19 link problems:');
  });

  test('stops when there is no build', () => {
    const { status, output } = run({
      'dist/index.html': null,
      'dist/skills.html': null,
      'dist/404.html': null,
      'dist/favicon.svg': null,
      'dist/sitemap-0.xml': null,
      'dist/index.md': null,
      'dist/skills.md': null,
      'dist/llms.txt': null,
    });
    expect(status).toBe(1);
    expect(output).toContain('Run npm run build first');
  });

  test('reports a link to a page or file the build does not have', () => {
    const output = problems({ 'dist/skills.html': page('/skills', '<h2 id="ci">ci</h2><a href="/install">Install</a><img src="/logo.svg" alt="">') });
    expect(output).toContain('/skills: /install points to /install, which the build does not have');
    expect(output).toContain('/skills: /logo.svg points to /logo.svg, which the build does not have');
  });

  test('reports a fragment the target page has no id for', () => {
    const output = problems({ 'dist/skills.html': page('/skills', '<h2 id="ci">ci</h2><a href="/#install">Home</a><a href="#cd">cd</a>') });
    expect(output).toContain('/skills: /#install points to #install, which / has no id for');
    expect(output).toContain('/skills: #cd points to #cd, which /skills has no id for');
  });

  test('reports trailing slashes and .html links, which clean URLs do not serve', () => {
    const output = problems({ 'dist/skills.html': page('/skills', '<h2 id="ci">ci</h2><a href="/skills/">a</a><a href="/skills.html">b</a>') });
    expect(output).toContain('/skills/ has a trailing slash; the site serves /skills');
    expect(output).toContain('/skills.html ends in .html; the site serves clean URLs');
  });

  test('reports a wrong canonical URL and a duplicate id', () => {
    const output = problems({
      'dist/skills.html': page('/skills', '<h2 id="ci">ci</h2><p id="ci">again</p>', 'https://codepail.dev/skills.html'),
    });
    expect(output).toContain('/skills: canonical URL is https://codepail.dev/skills.html, expected https://codepail.dev/skills');
    expect(output).toContain('/skills: id "ci" is used 2 times');
  });

  test('checks og:url, og:image and twitter:image like links', () => {
    const output = problems({
      'dist/skills.html': page(
        '/skills',
        '<h2 id="ci">ci</h2><meta property="og:image" content="https://codepail.dev/og.png"><meta name="twitter:image" content="/card.png">',
      ),
    });
    expect(output).toContain('https://codepail.dev/og.png points to /og.png, which the build does not have');
    expect(output).toContain('/card.png points to /card.png, which the build does not have');
  });

  test('reports repository links to missing files, the wrong kind of link and missing headings', () => {
    const links = [
      `${repo}/blob/main/skills/ci/CHANGELOG.md`,
      `${repo}/blob/main/skills`,
      `${repo}/tree/main/README.md`,
      `${repo}/blob/main/README.md#uninstall`,
      `${repo}/blob/main/README.md#not-a-heading`,
    ];
    const output = problems({
      'dist/skills.html': page('/skills', `<h2 id="ci">ci</h2>${links.map((l) => `<a href="${l}">x</a>`).join('')}`),
    });
    expect(output).toContain('points to skills/ci/CHANGELOG.md, which is not in the repository');
    expect(output).toContain(`${repo}/blob/main/skills uses /blob/ for a folder`);
    expect(output).toContain(`${repo}/tree/main/README.md uses /tree/ for a file`);
    expect(output).toContain('links to #uninstall, which README.md has no heading for');
    // A heading inside a code fence is not a heading on GitHub.
    expect(output).toContain('links to #not-a-heading, which README.md has no heading for');
  });

  test('reports pages missing from the sitemap and sitemap entries with no page', () => {
    const output = problems({ 'dist/sitemap-0.xml': sitemap(['/', '/install']) });
    expect(output).toContain('sitemap: /skills is missing');
    expect(output).toContain('sitemap: /install has no page');
  });

  test('reports a file that names the old repository', () => {
    // Built in two parts, like check-links.mjs, so this file does not name it either.
    const old = ['jesselpalmer', 'agent-skills'].join('/');
    const output = problems({ 'dist/app.js': `fetch("https://github.com/${old}")`, 'dist/skills.md': `# Skills\n\nSee ${old}.\n` });
    expect(output).toContain(`app.js: names the old repository ${old}`);
    expect(output).toContain(`skills.md: names the old repository ${old}`);
  });
});

describe("check-links on links to the recorded runs' commit, in a repository with history", () => {
  /**
   * The fixture's repository with two commits: the one the runs ran on, whose install.py has three
   * lines and can be run, as the real one can, and which has an AGENTS.md, a folder notes/ with a
   * file named in another script and a symbolic link in it, and a submodule at vendor/lib; then the
   * site's, where install.py has one.
   * Returns the fixture and both commits.
   */
  function history(): { root: string; recorded: string; head: string } {
    const root = fixture();
    const folder = path.join(root, 'repo');
    const git = (...args: string[]) => gitIn(folder, ...args);
    git('init', '-q');
    write(folder, { 'install.py': 'one\ntwo\nthree\n', 'AGENTS.md': '# Agents\n', 'notes/a.md': 'a\n', 'notes/\u00fc.md': '\u00fc\n' });
    symlinkSync('a.md', path.join(folder, 'notes', 'link.md'));
    git('add', '-A');
    git('update-index', '--chmod=+x', 'install.py');
    // A submodule is an entry naming another repository's commit, which need not be here.
    git('update-index', '--add', '--cacheinfo', `160000,${'c'.repeat(40)},vendor/lib`);
    git('commit', '-q', '-m', 'the runs ran here');
    const recorded = git('rev-parse', 'HEAD');
    write(folder, { 'install.py': 'one\n', 'website/src/data/demos.yaml': `recording:\n  commit: ${recorded}\n` });
    git('add', '-A');
    git('commit', '-q', '-m', 'the site describes this');
    return { root, recorded, head: git('rev-parse', 'HEAD') };
  }

  /** Checks the fixture with one page of links to files at a commit, as the site describes `head`. */
  function linking(root: string, head: string, links: string[]) {
    write(root, { 'dist/skills.html': page('/skills', `<h2 id="ci">ci</h2>${links.map((link) => `<a href="${link}">x</a>`).join('')}`) });
    return check(root, head);
  }

  test('passes lines that the file has at that commit, though it no longer has them', () => {
    const { root, recorded, head } = history();
    // git names ü.md as it is, not quoted, so its name is found.
    const { status, output } = linking(root, head, [`${repo}/blob/${recorded}/install.py#L2-L3`, `${repo}/blob/${head}/install.py#L1`, `${repo}/blob/${recorded}/notes/%C3%BC.md#L1`]);
    expect(status, output).toBe(0);
  });

  test('passes lines of a file outside the inputs there, since what a commit holds never changes', () => {
    const { root, recorded, head } = history();
    const { status, output } = linking(root, head, [`${repo}/blob/${recorded}/AGENTS.md#L1`]);
    expect(status, output).toBe(0);
  });

  test("reports lines it doesn't have there, a file it doesn't have, and a link without lines", () => {
    const { root, recorded, head } = history();
    const short = recorded.slice(0, 7);
    const { status, output } = linking(root, head, [`${repo}/blob/${recorded}/install.py#L3-L4`, `${repo}/blob/${recorded}/missing.py#L1`, `${repo}/blob/${recorded}/install.py`]);
    expect(status).toBe(1);
    expect(output).toContain(`install.py#L3-L4 links to lines 3-4, which install.py does not have at commit ${short}`);
    expect(output).toMatch(new RegExp(`points to missing\\.py, which commit ${short} doesn't have$`, 'm'));
    expect(output).toContain("links to the recorded runs' commit without line numbers");
  });

  test('reports a link there to a folder, or to no file at all, which git would show as a list of files', () => {
    const { root, recorded, head } = history();
    const short = recorded.slice(0, 7);
    const { status, output } = linking(root, head, [`${repo}/blob/${recorded}/notes#L1`, `${repo}/blob/${recorded}/#L1`, `${repo}/blob/${recorded}`]);
    expect(status).toBe(1);
    expect(output).toContain(`${repo}/blob/${recorded}/notes#L1 points to notes, which is a folder at commit ${short}, not a file`);
    expect(output).toContain(`${repo}/blob/${recorded}/#L1 links to the recorded runs' commit without naming a file`);
    expect(output).toContain(`${repo}/blob/${recorded} links to the recorded runs' commit without naming a file`);
    expect(output).toContain('3 link problems:');
  });

  test('reports a path there that is not in normal form, leads outside, or reads as a pattern, and goes on checking', () => {
    const { root, recorded, head } = history();
    const short = recorded.slice(0, 7);
    const at = `${repo}/blob/${recorded}`;
    const links = ['install.py/#L1', 'notes//a.md#L1', 'notes/../install.py#L1', './#L1', '../AGENTS.md#L1', ':(top)AGENTS.md#L1', 'install.py%00#L1', 'missing.py#L1', '/install.py#L1'];
    const { status, output } = linking(root, head, links.map((link) => `${at}/${link}`));
    expect(status).toBe(1);
    expect(output).toContain(`${at}/install.py/#L1 points to install.py/, which should be written install.py`);
    expect(output).toContain(`${at}/notes//a.md#L1 points to notes//a.md, which should be written notes/a.md`);
    expect(output).toContain(`${at}/notes/../install.py#L1 points to notes/../install.py, which should be written install.py`);
    expect(output).toContain(`${at}/./#L1 points to ./, which is the repository's root. Leave the path out.`);
    expect(output).toContain(`${at}/../AGENTS.md#L1 points to ../AGENTS.md, which is outside the repository`);
    // A name, not pathspec magic for the top of the repository: git is told to read paths as names,
    // and only an entry with this very name counts.
    expect(output).toContain(`${at}/:(top)AGENTS.md#L1 points to :(top)AGENTS.md, which commit ${short} doesn't have`);
    expect(output).toContain(`${at}//install.py#L1 points to /install.py, which should be written install.py`);
    expect(output).toContain(`${at}/install.py%00#L1 has a NUL character in its path, which no path can have`);
    expect(output).toContain(`${at}/missing.py#L1 points to missing.py, which commit ${short} doesn't have`);
    expect(output).toContain(`${links.length} link problems:`);
  });

  test('reports a link there to a symbolic link or a submodule, which GitHub would not show as lines of a file', () => {
    const { root, recorded, head } = history();
    const short = recorded.slice(0, 7);
    const { status, output } = linking(root, head, [`${repo}/blob/${recorded}/notes/link.md#L1`, `${repo}/blob/${recorded}/vendor/lib#L1`]);
    expect(status).toBe(1);
    expect(output).toContain(`${repo}/blob/${recorded}/notes/link.md#L1 points to notes/link.md, which is a symbolic link at commit ${short}. Link to the file it points to, which GitHub shows.`);
    expect(output).toContain(`${repo}/blob/${recorded}/vendor/lib#L1 points to vendor/lib, which is a submodule at commit ${short}, not a file`);
    expect(output).toContain('2 link problems:');
  });

  test('reports a recording commit the clone does not have, with the command that gets it', () => {
    const { root, head } = history();
    const absent = 'b'.repeat(40);
    write(root, { 'repo/website/src/data/demos.yaml': `recording:\n  commit: ${absent}\n` });
    const { status, output } = linking(root, head, [`${repo}/blob/${absent}/install.py#L1`]);
    expect(status).toBe(1);
    expect(output).toContain(`points to commit bbbbbbb, which this clone doesn't have. Get it with: git fetch origin ${absent}. git: fatal: Not a valid object name`);
  });
});

describe('check-links on the Markdown copies', () => {
  test('reports a page that announces no copy, a copy the build lacks, and a 404 page that announces one', () => {
    const output = problems({
      'dist/skills.html': page('/skills', '<h2 id="ci">ci</h2><a href="/">Home</a>', undefined, null),
      'dist/index.md': null,
      'dist/404.html': page('/404', '<a href="/">Home</a>', 'https://codepail.dev/', '/404.md'),
      'dist/404.md': '# Not found\n',
    });
    expect(output).toContain('/skills: has no <link rel="alternate" type="text/markdown">');
    expect(output).toContain('/: its Markdown copy /index.md is not in the build');
    expect(output).toContain('/404: announces a Markdown copy');
    expect(output).toContain('/skills.md: no page announces this Markdown copy');
  });

  test('reports links in copies and llms.txt that lead nowhere, or that only work on this site', () => {
    const output = problems({
      'dist/index.md': [
        '# Home',
        '',
        '[gone](https://codepail.dev/gone.md)',
        '[no id](https://codepail.dev/skills.md#nope)',
        '[relative](/skills.md)',
        `[missing file](${repo}/blob/main/skills/missing.md)`,
        '[script](javascript:alert(1))',
        '[mail](mailto:nobody)',
      ].join('\n'),
      'dist/llms.txt': '# Codepail\n\n- [Gone](https://codepail.dev/runs/gone.md)\n- [Page](https://codepail.dev/nowhere)\n',
    });
    expect(output).toContain('/index.md: https://codepail.dev/gone.md points to /gone.md, which is no page\'s Markdown copy');
    expect(output).toContain('/index.md: https://codepail.dev/skills.md#nope points to an id that /skills does not have');
    expect(output).toContain('/index.md: /skills.md should be an absolute URL');
    expect(output).toContain('/index.md: https://github.com/jesselpalmer/codepail/blob/main/skills/missing.md points to skills/missing.md, which is not in the repository');
    expect(output).toContain('/index.md: javascript:alert(1) is not an http, https or mailto: link');
    expect(output).toContain('/index.md: mailto:nobody has "nobody" where an email address goes');
    expect(output).toContain('/llms.txt: https://codepail.dev/runs/gone.md points to /runs/gone.md');
    expect(output).toContain('/llms.txt: https://codepail.dev/nowhere points to /nowhere, which the build does not have');
  });
});
