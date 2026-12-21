import { existsSync, readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import type { Element, Root } from 'hast';
import { fromHtml } from 'hast-util-from-html';
import { pageMarkdown } from './html-to-markdown.ts';

/**
 * After the build (astro.config.ts), writes the Markdown copy of every page that announces one in
 * its head with <link rel="alternate" type="text/markdown">, next to the page, then llms-full.txt:
 * each copy that llms.txt lists outside its Optional section, in the order it lists them. The
 * copies are made from the built pages, so they say what the pages say.
 */

interface BuiltPage {
  readonly file: string;
  readonly tree: Root;
  readonly copy: string;
  readonly canonical: URL;
  readonly title: string;
  readonly description: string;
}

function walk(folder: string): string[] {
  return readdirSync(folder).flatMap((name) => {
    const full = path.join(folder, name);
    return statSync(full).isDirectory() ? walk(full) : [full];
  });
}

function elements(node: Root | Element, tag: string): Element[] {
  return node.children.flatMap((child) => (child.type === 'element' ? [...(child.tagName === tag ? [child] : []), ...elements(child, tag)] : []));
}

const list = (value: unknown) => (Array.isArray(value) ? value.map(String) : typeof value === 'string' ? value.split(/\s+/) : []);
const textOf = (el: Element): string => el.children.map((child) => (child.type === 'text' ? child.value : child.type === 'element' ? textOf(child) : '')).join('');

/** The page's announced Markdown copy and the facts its head gives about it, or null for a page without one. */
function readPage(file: string, dist: string, origin: URL): BuiltPage | null {
  const tree = fromHtml(readFileSync(file, 'utf8'));
  const [head] = elements(tree, 'head');
  if (head === undefined) throw new Error(`${path.relative(dist, file)} has no <head>.`);
  const links = elements(head, 'link');
  const alternate = links.find((link) => list(link.properties['rel']).includes('alternate') && link.properties['type'] === 'text/markdown');
  if (alternate === undefined) return null;
  const where = path.relative(dist, file);
  const href = alternate.properties['href'];
  const canonical = links.find((link) => list(link.properties['rel']).includes('canonical'))?.properties['href'];
  if (typeof href !== 'string' || !href.startsWith('/') || !href.endsWith('.md')) throw new Error(`${where}: its Markdown copy should be a path on this site ending in .md, not ${String(href)}.`);
  if (typeof canonical !== 'string') throw new Error(`${where} announces a Markdown copy but has no canonical URL.`);
  const description = elements(head, 'meta').find((meta) => meta.properties['name'] === 'description')?.properties['content'];
  const [titleElement] = elements(head, 'title');
  const title = titleElement === undefined ? '' : textOf(titleElement).trim();
  if (title === '') throw new Error(`${where} announces a Markdown copy but has no <title>.`);
  if (typeof description !== 'string' || description.trim() === '') throw new Error(`${where} announces a Markdown copy but has no description.`);
  return { file, tree, copy: href, canonical: new URL(canonical, origin), title, description };
}

/** YAML front matter: a JSON string is a valid YAML string, whatever it holds. */
function frontMatter(page: BuiltPage): string {
  return ['---', `title: ${JSON.stringify(page.title)}`, `description: ${JSON.stringify(page.description)}`, `url: ${page.canonical.href}`, '---', ''].join('\n');
}

export function writeMarkdownCopies(dist: string, origin: URL): { pages: number; fullText: boolean } {
  const pages = walk(dist)
    .filter((file) => file.endsWith('.html'))
    .map((file) => readPage(file, dist, origin))
    .filter((page) => page !== null);
  const copyOf = new Map(pages.map((page) => [page.canonical.pathname, page.copy]));
  const seen = new Set<string>();
  for (const page of pages) {
    if (seen.has(page.copy)) throw new Error(`Two pages announce the same Markdown copy, ${page.copy}.`);
    seen.add(page.copy);
    const target = path.join(dist, page.copy);
    if (existsSync(target)) throw new Error(`${page.copy} is already in the build, so the Markdown copy of ${page.canonical.pathname} would replace it.`);
    const markdown = pageMarkdown(page.tree, { page: page.canonical, twin: (pathname) => copyOf.get(pathname) });
    writeFileSync(target, `${frontMatter(page)}\n${markdown}`);
  }
  const fullText = writeFullText(dist, origin);
  return { pages: pages.length, fullText };
}

/**
 * A copy as one part of llms-full.txt: its front matter dropped, because in the middle of a file
 * its --- lines read as rules, and its title first with its address under it.
 */
function fullTextPart(copy: string, href: string): string {
  const front = /^---\n([\s\S]*?)\n---\n/.exec(copy);
  const url = front === null ? undefined : /^url: (\S+)$/m.exec(front[1] ?? '')?.[1];
  if (front === null || url === undefined) throw new Error(`${href} has no front matter with its url.`);
  const lines = copy.slice(front[0].length).trim().split('\n');
  // The title is the first # heading, before any code block (a shell comment can start with "# ").
  const fenceAt = lines.findIndex((line) => line.trimStart().startsWith('```'));
  const at = lines.slice(0, fenceAt < 0 ? lines.length : fenceAt).findIndex((line) => line.startsWith('# '));
  if (at < 0) throw new Error(`${href} has no # title, so llms-full.txt can't put its address under it.`);
  // The title leads the part, and a breadcrumb above it moves below it with the rest.
  const rest = [...lines.slice(0, at), ...lines.slice(lines[at + 1] === '' ? at + 2 : at + 1)];
  while (rest[0] === '') rest.shift();
  return [lines[at], '', `Source: ${url}`, '', ...rest].join('\n');
}

/**
 * llms-full.txt: llms.txt's title and summary, then every Markdown copy it lists outside the
 * Optional section. False when the build has no llms.txt.
 */
function writeFullText(dist: string, origin: URL): boolean {
  const index = path.join(dist, 'llms.txt');
  if (!existsSync(index)) return false;
  const [intro = '', ...sections] = readFileSync(index, 'utf8').split(/^(?=## )/m);
  const summary = intro.split('\n').filter((line) => line.startsWith('# ') || line.startsWith('> ')).join('\n\n');
  const parts = [summary];
  for (const section of sections) {
    if (/^## Optional\s*$/m.test(section.split('\n')[0] ?? '')) continue;
    for (const [, href = ''] of section.matchAll(/^- \[[^\]]*\]\(([^)\s]+)\)/gm)) {
      const url = new URL(href);
      if (url.origin !== origin.origin || !url.pathname.endsWith('.md')) continue;
      const file = path.join(dist, decodeURIComponent(url.pathname));
      if (!existsSync(file)) throw new Error(`llms.txt lists ${href}, which the build has no Markdown copy for.`);
      parts.push(fullTextPart(readFileSync(file, 'utf8'), href));
    }
  }
  writeFileSync(path.join(dist, 'llms-full.txt'), `${parts.join('\n\n')}\n`);
  return true;
}
