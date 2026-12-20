import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { afterEach, describe, expect, test } from 'vitest';
import { writeMarkdownCopies } from '../../src/lib/agents/copies.ts';

const origin = new URL('https://codepail.dev');

/** A built page that announces its Markdown copy, as Head.astro writes it. */
function page(pathname: string, main: string, { title = 'A page · Codepail', description = 'What the page says.' } = {}): string {
  const copy = `${pathname === '/' ? '/index' : pathname}.md`;
  return [
    '<!doctype html><html><head>',
    title === '' ? '' : `<title>${title}</title>`,
    description === '' ? '' : `<meta name="description" content="${description}">`,
    `<link rel="canonical" href="https://codepail.dev${pathname}">`,
    `<link rel="alternate" type="text/markdown" href="${copy}">`,
    `</head><body><main>${main}</main></body></html>`,
  ].join('');
}

const LLMS = '# Codepail\n\n> Skills for the rest of the job.\n\nA note.\n\n## Docs\n\n- [Home](https://codepail.dev/index.md): the home page\n- [Get started](https://codepail.dev/start.md): install\n\n## Optional\n\n- [A run](https://codepail.dev/runs/ci.md): not built here\n';

const made: string[] = [];
afterEach(() => {
  for (const dist of made.splice(0)) rmSync(dist, { recursive: true, force: true });
});

function dist(files: Readonly<Record<string, string>>): string {
  const folder = mkdtempSync(path.join(tmpdir(), 'codepail-copies-'));
  made.push(folder);
  for (const [name, text] of Object.entries(files)) {
    mkdirSync(path.dirname(path.join(folder, name)), { recursive: true });
    writeFileSync(path.join(folder, name), text);
  }
  return folder;
}

const home = page('/', '<h1>Skills for the rest of the job.</h1><p>Seventeen skills.</p>');
const start = page('/start', '<p><a href="/">Home</a> / <b>Get started</b></p><h1>Get started</h1><p>Three steps.</p>', { title: 'Get started · Codepail' });

describe('the Markdown copies', () => {
  test('each page gets one beside it, with its title, description and address in front matter', () => {
    const folder = dist({ 'index.html': home, 'start.html': start, 'llms.txt': LLMS });
    expect(writeMarkdownCopies(folder, origin)).toEqual({ pages: 2, fullText: true });
    expect(readFileSync(path.join(folder, 'start.md'), 'utf8')).toBe(
      '---\ntitle: "Get started · Codepail"\ndescription: "What the page says."\nurl: https://codepail.dev/start\n---\n\n[Home](https://codepail.dev/index.md) / **Get started**\n\n# Get started\n\nThree steps.\n',
    );
  });

  test('llms-full.txt holds the copies llms.txt lists outside Optional, in its order, each under its title and address, without front matter', () => {
    const folder = dist({ 'index.html': home, 'start.html': start, 'llms.txt': LLMS });
    writeMarkdownCopies(folder, origin);
    expect(readFileSync(path.join(folder, 'llms-full.txt'), 'utf8')).toBe(
      [
        '# Codepail',
        '',
        '> Skills for the rest of the job.',
        '',
        '# Skills for the rest of the job.',
        '',
        'Source: https://codepail.dev/',
        '',
        'Seventeen skills.',
        '',
        '# Get started',
        '',
        'Source: https://codepail.dev/start',
        '',
        '[Home](https://codepail.dev/index.md) / **Get started**',
        '',
        'Three steps.',
        '',
      ].join('\n'),
    );
  });

  test('llms-full.txt follows the order of llms.txt, not of the files', () => {
    const folder = dist({ 'index.html': home, 'start.html': start, 'llms.txt': LLMS.replace(/^(- \[Home\].*)\n(- \[Get started\].*)$/m, '$2\n$1') });
    writeMarkdownCopies(folder, origin);
    const sources = readFileSync(path.join(folder, 'llms-full.txt'), 'utf8').split('\n').filter((line) => line.startsWith('Source: '));
    expect(sources).toEqual(['Source: https://codepail.dev/start', 'Source: https://codepail.dev/']);
  });

  test('a # line in a code block is never taken for the title', () => {
    const coded = page('/start', '<pre><code class="language-sh"># not a title\nls</code></pre><h1>Get started</h1>');
    expect(() => writeMarkdownCopies(dist({ 'index.html': home, 'start.html': coded, 'llms.txt': LLMS }), origin)).toThrow(/start\.md has no # title/);
  });

  test('a page without a title or a description stops the build', () => {
    expect(() => writeMarkdownCopies(dist({ 'start.html': page('/start', '<h1>Get started</h1>', { title: '' }) }), origin)).toThrow(/start\.html announces a Markdown copy but has no <title>/);
    expect(() => writeMarkdownCopies(dist({ 'start.html': page('/start', '<h1>Get started</h1>', { description: '' }) }), origin)).toThrow(/has no description/);
  });

  test('a copy never replaces a file already in the build', () => {
    expect(() => writeMarkdownCopies(dist({ 'start.html': start, 'start.md': 'mine' }), origin)).toThrow(/already in the build/);
  });

  test('llms.txt listing a page with no copy stops the build', () => {
    expect(() => writeMarkdownCopies(dist({ 'index.html': home, 'llms.txt': LLMS }), origin)).toThrow(/lists https:\/\/codepail\.dev\/start\.md, which the build has no Markdown copy for/);
  });

  test('a copy without a # title stops llms-full.txt, which leads each part with it', () => {
    const untitled = page('/start', '<p>No heading here.</p>');
    expect(() => writeMarkdownCopies(dist({ 'index.html': home, 'start.html': untitled, 'llms.txt': LLMS }), origin)).toThrow(/start\.md has no # title/);
  });
});
