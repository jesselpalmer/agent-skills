import { spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { afterEach, describe, expect, test } from 'vitest';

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
        '<a href="https://example.com/">Elsewhere</a>',
      ].join(''),
    ),
    'dist/skills.html': page('/skills', '<h2 id="ci">ci</h2><a href="/">Home</a>'),
    // The 404 page is served at any path, so its canonical URL is not compared with its own.
    'dist/404.html': page('/404', '<a href="/">Home</a>', 'https://codepail.dev/', null),
    'dist/index.md': `# Home\n\n[Skills](https://codepail.dev/skills.md#ci), [top](https://codepail.dev/index.md#top) and [Install](${repo}/blob/main/README.md#install).\n\n\`[not a link](nowhere)\`\n`,
    'dist/skills.md': '# Skills\n\n```text\n[not a link](nowhere)\n```\n',
    'dist/llms.txt': '# Codepail\n\n- [Home](https://codepail.dev/index.md): the home page\n- [Elsewhere](https://example.com/)\n',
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

function run(changes: Record<string, string | null> = {}) {
  const root = mkdtempSync(path.join(tmpdir(), 'codepail-links-'));
  folders.push(root);
  const files: Record<string, string | null> = { ...cleanFiles(), ...changes };
  for (const [file, text] of Object.entries(files)) {
    if (text === null) continue;
    mkdirSync(path.dirname(path.join(root, file)), { recursive: true });
    writeFileSync(path.join(root, file), text);
  }
  const result = spawnSync(process.execPath, [script, path.join(root, 'dist'), path.join(root, 'repo')], {
    encoding: 'utf8',
  });
  return { status: result.status, output: `${result.stdout}${result.stderr}` };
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
    expect(output).toContain('Links OK: 3 pages, 11 internal links, 4 links to repository files, 5 links in 3 Markdown and text files. 1 other external links');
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
    // The fixture is no git repository, so it has no commit at all.
    expect(problems({ ...linked, 'repo/website/src/data/demos.yaml': `recording:\n  commit: ${commit}\n` })).toContain("points to commit aaaaaaa, which this clone doesn't have (a shallow clone needs fetch-depth: 0). git: fatal: not a git repository");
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
      `${repo}/blob/main/CHANGELOG.md`,
      `${repo}/blob/main/skills`,
      `${repo}/tree/main/README.md`,
      `${repo}/blob/main/README.md#uninstall`,
      `${repo}/blob/main/README.md#not-a-heading`,
    ];
    const output = problems({
      'dist/skills.html': page('/skills', `<h2 id="ci">ci</h2>${links.map((l) => `<a href="${l}">x</a>`).join('')}`),
    });
    expect(output).toContain('points to CHANGELOG.md, which is not in the repository');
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
        `[missing file](${repo}/blob/main/missing.md)`,
        '[script](javascript:alert(1))',
      ].join('\n'),
      'dist/llms.txt': '# Codepail\n\n- [Gone](https://codepail.dev/runs/gone.md)\n- [Page](https://codepail.dev/nowhere)\n',
    });
    expect(output).toContain('/index.md: https://codepail.dev/gone.md points to /gone.md, which is no page\'s Markdown copy');
    expect(output).toContain('/index.md: https://codepail.dev/skills.md#nope points to an id that /skills does not have');
    expect(output).toContain('/index.md: /skills.md should be an absolute URL');
    expect(output).toContain('/index.md: https://github.com/jesselpalmer/codepail/blob/main/missing.md points to missing.md, which is not in the repository');
    expect(output).toContain('/index.md: javascript:alert(1) is not a web link');
    expect(output).toContain('/llms.txt: https://codepail.dev/runs/gone.md points to /runs/gone.md');
    expect(output).toContain('/llms.txt: https://codepail.dev/nowhere points to /nowhere, which the build does not have');
  });
});
