import path from 'node:path';
import { createMarkdownProcessor, type MarkdownHeading } from '@astrojs/markdown-remark';
import type { Element, ElementContent, Root } from 'hast';
import type { Root as MdastRoot } from 'mdast';
import GithubSlugger from 'github-slugger';
import { visit } from 'unist-util-visit';
import { sourceUrl } from '../site.ts';
import { codeWords, needsBreaks, pieceClass } from './code-breaks.ts';

/**
 * Renders Markdown from the repository (skill instructions, README cells, test scenarios) the way
 * the rest of the site shows code: plain, with long inline code breaking only where
 * lib/code-breaks.ts allows, never inside a flag. Links between skills point at the skill pages on this site, and links to other
 * repository files point at GitHub, so nothing breaks when a file is shown outside the repository.
 */
export interface RenderedMarkdown {
  html: string;
  headings: MarkdownHeading[];
}

export interface RenderOptions {
  /** Levels to add to each heading (or take away, below zero), so it fits under the page's own. */
  headingOffset?: number;
  /**
   * In-page links of the rendered file that have a home on this site, by fragment. A README
   * section shown on /start links to #compatibility, which the site maps to /start#compatibility.
   */
  anchors?: Readonly<Record<string, string>>;
  /** Give shell code blocks a copy button. For README steps, not for a skill's instructions. */
  copyShell?: boolean;
  /**
   * Prefix for heading ids, for pages that show several documents with the same headings, such
   * as two reports that both have a "Cause" section.
   */
  idPrefix?: string;
  /**
   * Pass raw HTML in the Markdown through to the page (the default, for the project's own files).
   * Recorded agent runs quote logs and other people's text, so they set this to false and any
   * HTML in them shows as text.
   */
  rawHtml?: boolean;
}

interface PluginOptions extends Required<RenderOptions> {
  /** Repository path of the file being rendered, such as skills/ci/SKILL.md. */
  file: string;
  skillNames: ReadonlySet<string>;
}

const SHELL = new Set(['sh', 'shell', 'bash', 'zsh', 'console']);

/**
 * Prefix for the ids of a SKILL.md's headings on its skill page, which has section ids of its own
 * (such as #examples) that a heading in the file could otherwise repeat.
 */
export const SKILL_HEADING_PREFIX = 'md-';

const SCHEME = /^([a-z][a-z0-9+.-]*):/i;
const SAFE_SCHEMES = new Set(['http', 'https', 'mailto']);

/**
 * Where a link in a repository file should point on the website. Paths resolve the way GitHub
 * resolves them: relative to the file, or to the repository root when they start with /.
 */
export function resolveRepoLink(
  href: string,
  file: string,
  skillNames: ReadonlySet<string>,
  anchors: Readonly<Record<string, string>> = {},
): string {
  const scheme = SCHEME.exec(href)?.[1]?.toLowerCase();
  if (scheme !== undefined) {
    if (!SAFE_SCHEMES.has(scheme)) throw new Error(`${file} has a ${scheme}: link, which the website doesn't show: ${href}`);
    return href;
  }
  if (href.startsWith('//')) return `https:${href}`;
  if (href.startsWith('#')) {
    const mapped = anchors[href.slice(1)];
    if (mapped !== undefined) return mapped;
    // A skill page shows the whole SKILL.md, so its anchors point there; the link works from any
    // page that quotes the file. Other files are shown in parts, so their anchors go to GitHub.
    const own = /^skills\/([a-z0-9-]+)\/SKILL\.md$/.exec(file)?.[1];
    if (own !== undefined && skillNames.has(own)) return `/skills/${own}#${SKILL_HEADING_PREFIX}${href.slice(1)}`;
    return `${sourceUrl(file)}${href}`;
  }
  const [target = '', fragment] = href.split('#', 2);
  const resolved = target.startsWith('/')
    ? path.posix.normalize(target.slice(1))
    : path.posix.normalize(path.posix.join(path.posix.dirname(file), target));
  const skill = /^skills\/([a-z0-9-]+)\/SKILL\.md$/.exec(resolved)?.[1];
  if (skill !== undefined && skillNames.has(skill)) {
    return `/skills/${skill}${fragment ? `#${SKILL_HEADING_PREFIX}${fragment}` : ''}`;
  }
  if (resolved.startsWith('..')) {
    throw new Error(`${file} links outside the repository: ${href}`);
  }
  const isFolder = target.endsWith('/');
  return `${sourceUrl(resolved, isFolder ? 'tree' : 'blob')}${fragment ? `#${fragment}` : ''}`;
}

function textOf(node: Element | Root): string {
  let text = '';
  visit(node, 'text', (child) => {
    text += child.value;
  });
  return text;
}

/** The language a fenced block names, from the `language-xxx` class on its code element. */
function languageOf(pre: Element): string | undefined {
  const code = pre.children.find((child): child is Element => child.type === 'element' && child.tagName === 'code');
  const classes = code?.properties['className'];
  if (!Array.isArray(classes)) return undefined;
  for (const name of classes) {
    if (typeof name === 'string' && name.startsWith('language-')) return name.slice('language-'.length);
  }
  return undefined;
}

/**
 * What a shell block holds, named by its opening words so that no two Copy buttons on a page
 * share a name: "the npx skills add command", or "the 3 commands from git clone". The words stop
 * at the first path, quote or variable.
 */
function commandsName(lines: readonly string[]): string {
  const words: string[] = [];
  for (const word of (lines[0] ?? '').split(' ')) {
    if (words.length === 3 || /[/~'"$]/.test(word)) break;
    words.push(word);
  }
  const head = words.join(' ');
  if (head === '') throw new Error(`A shell block starts with a path, a quote or a variable, so its Copy button has no name: ${lines[0] ?? ''}`);
  return lines.length > 1 ? `the ${lines.length} commands from ${head}` : `the ${head} command`;
}

/**
 * Wrap a shell block the way CommandBlock.astro does: one line per command after a "$" that is
 * neither read out nor copied, each shell word unbreakable, and a Copy button that scripts/site.ts
 * wires up. A block of several commands gets a head row labeled Terminal, so its "$" is never
 * mistaken for Codex's $name. `names` holds the Copy buttons' names so far in this document.
 */
function copyable(pre: Element, names: Set<string>): Element {
  const command = textOf(pre).replace(/\n+$/, '');
  const code = pre.children.find((child): child is Element => child.type === 'element' && child.tagName === 'code');
  if (code === undefined) throw new Error('A shell block has no code element to copy.');
  const lines = command.split('\n');
  code.properties = {};
  code.children = lines.map((line, i) => ({
    type: 'element' as const,
    tagName: 'span',
    properties: { className: ['cmd-line'] },
    children: [
      { type: 'element' as const, tagName: 'span', properties: { className: ['ps'], ariaHidden: 'true' }, children: [{ type: 'text' as const, value: '$ ' }] },
      ...codeBreakNodes(line),
      // As in commandLinesHtml (code-breaks.ts): it keeps the commands apart when Firefox copies them.
      ...(i < lines.length - 1 ? [{ type: 'text' as const, value: '\n' }] : []),
    ],
  }));
  const what = commandsName(lines);
  // Two Copy buttons with one name would be told apart by nothing but their place on the page.
  if (names.has(what)) throw new Error(`Two shell blocks in one document would both be named "${what}". Give one of them a different first command.`);
  names.add(what);
  // Focusable and named in the HTML, as a block that scrolls sideways must be; scripts/site.ts
  // takes that off again wherever the block fits.
  const name = what.replace(/^t/, 'T');
  pre.properties = { dataName: name, tabIndex: 0, role: 'region', ariaLabel: name };
  const button: Element = {
    type: 'element',
    tagName: 'button',
    properties: { className: ['copy'], type: 'button', dataCopy: command, ariaLabel: `Copy ${what}` },
    children: [{ type: 'text', value: 'Copy' }],
  };
  if (lines.length === 1) {
    return { type: 'element', tagName: 'div', properties: { className: ['block', 'cmd', 'one'] }, children: [pre, button] };
  }
  const head: Element = {
    type: 'element',
    tagName: 'div',
    properties: { className: ['block-head'] },
    children: [{ type: 'element', tagName: 'span', properties: { className: ['label'] }, children: [{ type: 'text', value: 'Terminal' }] }, button],
  };
  return { type: 'element', tagName: 'div', properties: { className: ['block', 'cmd'] }, children: [head, pre] };
}

/** Inline code split into unbreakable pieces (see lib/code-breaks.ts). */
function codeBreakNodes(text: string): ElementContent[] {
  return codeWords(text).flatMap((pieces, i): ElementContent[] => [
    ...(i > 0 ? [{ type: 'text' as const, value: ' ' }] : []),
    ...pieces.flatMap((piece, j): ElementContent[] => [
      ...(j > 0 ? [{ type: 'element' as const, tagName: 'wbr', properties: {}, children: [] }] : []),
      { type: 'element', tagName: 'span', properties: { className: [pieceClass(piece)] }, children: [{ type: 'text', value: piece }] },
    ]),
  ]);
}

/** A table of this many columns or fewer is laid out as rows of named cells on small screens. */
const NAMED_COLUMNS = 5;
/** A table this wide is shown as rows of named cells until the page is 1200 px wide (site.css). */
const WIDE_COLUMNS = 4;
/** Characters: a shorter cell sits on the same line as its column's name. */
const SHORT_CELL = 28;

const cellsOf = (row: Element) => row.children.filter((child): child is Element => child.type === 'element' && (child.tagName === 'td' || child.tagName === 'th'));
const rowsOf = (part: Element | undefined) => (part?.children ?? []).filter((child): child is Element => child.type === 'element' && child.tagName === 'tr');
const partOf = (table: Element, tagName: string) => table.children.find((child): child is Element => child.type === 'element' && child.tagName === tagName);

/**
 * Lay a table out as the design does: columns where there is room, and below that rows of named
 * cells (site.css). Each body cell starts with its column's name, which shows only where the
 * header row is hidden, and which the page's Markdown copy leaves out. A table with more columns
 * than that layout reads well with is left as it is, for scrollable to wrap. Returns whether the
 * table was laid out.
 */
function namedCells(table: Element): boolean {
  const head = partOf(table, 'thead');
  const body = partOf(table, 'tbody');
  const columns = Math.max(0, ...[...rowsOf(head), ...rowsOf(body)].map((row) => cellsOf(row).length));
  if (columns > NAMED_COLUMNS) return false;
  const names = rowsOf(head).flatMap(cellsOf);
  const named = names.some((name) => textOf(name).trim() !== '');
  table.properties['className'] = ['md-table', ...(named ? ['md-named'] : []), ...(columns >= WIDE_COLUMNS ? ['md-wide'] : [])];
  if (!named) return true;
  for (const row of rowsOf(body)) {
    cellsOf(row).forEach((cell, k) => {
      const name = names[k];
      if (cell.tagName !== 'td' || name === undefined || textOf(name).trim() === '') return;
      if (textOf(cell).trim().length <= SHORT_CELL) cell.properties['className'] = ['md-in'];
      const label: Element = { type: 'element', tagName: 'span', properties: { className: ['md-th'], dataMd: 'skip' }, children: structuredClone(name.children) };
      cell.children = [label, { type: 'text', value: ' ' }, ...cell.children];
    });
  }
  return true;
}

/**
 * Wrap a table so it scrolls sideways on small screens, labeled by its column headings. Labels
 * must be unique on a page, so a repeated one gets a number. The count is per rendered document:
 * a page that renders several documents relies on their tables having different headings, which
 * the axe checks in the browser tests confirm.
 */
function scrollable(table: Element, used: Map<string, number>): Element {
  const headings: string[] = [];
  visit(table, 'element', (cell: Element) => {
    if (cell.tagName === 'th' && headings.length < 4) headings.push(textOf(cell).trim());
  });
  const base = `Table: ${headings.join(', ')}`;
  const count = (used.get(base) ?? 0) + 1;
  used.set(base, count);
  return {
    type: 'element',
    tagName: 'div',
    properties: {
      className: ['table-scroll'],
      role: 'region',
      ariaLabel: count === 1 ? base : `${base} (${count})`,
      tabIndex: 0,
    },
    children: [table],
  };
}

/**
 * A Markdown table with an empty header row, such as | | |, is a list of name and value rows.
 * Drop the empty header and make each row's first cell its header, so the table has real headers.
 */
function nameValueTable(table: Element) {
  const head = table.children.find((child): child is Element => child.type === 'element' && child.tagName === 'thead');
  if (head === undefined || textOf(head).trim() !== '') return;
  table.children = table.children.filter((child) => child !== head);
  visit(table, 'element', (row: Element) => {
    if (row.tagName !== 'tr') return;
    const first = row.children.find((child): child is Element => child.type === 'element' && child.tagName === 'td');
    if (first !== undefined) {
      first.tagName = 'th';
      first.properties['scope'] = 'row';
    }
  });
}

function rehypeRepoLinks(options: PluginOptions) {
  return (tree: Root) => {
    visit(tree, 'element', (node: Element) => {
      if (node.tagName === 'table') nameValueTable(node);
    });
    if (options.idPrefix) {
      const slugger = new GithubSlugger();
      visit(tree, 'element', (node: Element) => {
        if (/^h[1-6]$/.test(node.tagName) && node.properties['id'] === undefined) {
          node.properties['id'] = `${options.idPrefix}${slugger.slug(textOf(node))}`;
        }
      });
    }
    const labels = new Map<string, number>();
    visit(tree, 'element', (node: Element, index, parent) => {
      if (node.tagName !== 'table' || parent === undefined || index === undefined) return;
      if (!namedCells(node)) parent.children[index] = scrollable(node, labels);
      return 'skip';
    });
    const names = new Set<string>();
    visit(tree, 'element', (node: Element, index, parent) => {
      if (node.tagName !== 'pre') return;
      // Long lines scroll sideways, so the block must take keyboard focus, and a name to announce.
      node.properties['tabIndex'] = 0;
      node.properties['ariaLabel'] = 'Code';
      const language = languageOf(node);
      if (!options.copyShell || language === undefined || !SHELL.has(language)) return 'skip';
      if (parent === undefined || index === undefined) return 'skip';
      parent.children[index] = copyable(node, names);
      return 'skip';
    });
    visit(tree, 'element', (node: Element) => {
      if (node.tagName === 'pre') return 'skip';
      if (node.tagName !== 'code') return;
      const [only] = node.children;
      if (node.children.length !== 1 || only?.type !== 'text' || !needsBreaks(only.value)) return;
      node.properties['className'] = ['code-breaks'];
      node.children = codeBreakNodes(only.value);
      return 'skip';
    });
    visit(tree, 'element', (node: Element) => {
      const level = /^h([1-6])$/.exec(node.tagName)?.[1];
      if (level !== undefined && options.headingOffset !== 0) {
        node.tagName = `h${Math.max(1, Math.min(6, Number(level) + options.headingOffset))}`;
        return;
      }
      if (node.tagName !== 'a') return;
      const href = node.properties['href'];
      if (typeof href !== 'string') return;
      const next = resolveRepoLink(href, options.file, options.skillNames, options.anchors);
      node.properties['href'] = next;
      if (/^https?:/.test(next) && !next.startsWith('https://codepail.dev')) {
        node.properties['rel'] = ['noopener'];
      }
    });
  };
}

/** Show raw HTML in the Markdown as text instead of passing it through to the page. */
function remarkHtmlAsText() {
  return (tree: MdastRoot) => {
    visit(tree, 'html', (node, index, parent) => {
      if (parent === undefined || index === undefined) return;
      parent.children[index] = { type: 'text', value: node.value };
    });
  };
}

const processors = new Map<string, Promise<Awaited<ReturnType<typeof createMarkdownProcessor>>>>();

function processorFor(options: PluginOptions) {
  // The link plugin needs the file's location, so each source file gets its own processor.
  const key = JSON.stringify({ ...options, skillNames: [...options.skillNames].sort() });
  let processor = processors.get(key);
  if (processor === undefined) {
    processor = createMarkdownProcessor({
      // Code stays one color: the design keeps code panels plain, and no highlighter runs.
      syntaxHighlight: false,
      // Show the repository's text as written: no curly quotes or dashes it does not have.
      smartypants: false,
      remarkPlugins: options.rawHtml ? [] : [remarkHtmlAsText],
      rehypePlugins: [[rehypeRepoLinks, options]],
    });
    processors.set(key, processor);
  }
  return processor;
}

export async function renderMarkdown(
  markdown: string,
  file: string,
  skillNames: ReadonlySet<string>,
  options: RenderOptions = {},
): Promise<RenderedMarkdown> {
  const processor = await processorFor({
    file,
    skillNames,
    headingOffset: options.headingOffset ?? 0,
    anchors: options.anchors ?? {},
    copyShell: options.copyShell ?? false,
    idPrefix: options.idPrefix ?? '',
    rawHtml: options.rawHtml ?? true,
  });
  const { code, metadata } = await processor.render(markdown);
  return { html: code, headings: metadata.headings };
}

/** Render one table cell or other short fragment, without the wrapping paragraph. */
/** Where the recorded runs live. Their text is shown as written, never as HTML. */
export const RECORDING_FOLDER = 'website/src/data/demos/';

/**
 * A recorded step's summary as Markdown to render. The recording flattens a command between
 * ~~~~sh fences onto the summary's one line; each becomes a code span, fenced with more backticks
 * than the command holds, so underscores and asterisks in it stay as typed.
 */
export function recordedSummary(text: string): string {
  return text.replace(/~~~~sh (.+?) ~~~~/g, (_, command: string) => {
    const fence = '`'.repeat(Math.max(0, ...[...command.matchAll(/`+/g)].map((run) => run[0].length)) + 1);
    return `${fence} ${command} ${fence}`;
  });
}

export async function renderInline(
  markdown: string,
  file: string,
  skillNames: ReadonlySet<string>,
  options: Pick<RenderOptions, 'anchors' | 'rawHtml'> = {},
): Promise<string> {
  const { html } = await renderMarkdown(markdown, file, skillNames, options);
  return html.replace(/^<p>([\s\S]*)<\/p>\s*$/, '$1');
}
